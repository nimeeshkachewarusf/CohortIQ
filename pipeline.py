import duckdb, hashlib, hmac, os, re
from pathlib import Path


def generic(label):
    s = " ".join(label.lower().split())
    for names, drug in [
        ("camila errin jolivette", "norethindrone"),
        ("kyleena mirena liletta", "levonorgestrel"),
        ("verzenio", "abemaciclib"),
        ("pulmozyme", "dornase alfa"),
        ("levora seasonique", "ethinyl estradiol / levonorgestrel"),
        ("trinessa ortho", "ethinyl estradiol / norgestimate"),
        ("estrostep norinyl", "ethinyl estradiol / norethindrone"),
        ("yaz", "drospirenone / ethinyl estradiol"),
        ("natazia", "estradiol valerate / dienogest"),
        ("nuvaring", "ethinyl estradiol / etonogestrel"),
    ]:
        if s.split()[0] in names.split():
            return drug
    s = re.sub(r"^(nda\d+ |abuse-deterrent )?(\d+[.\d]* *(ml|hr|actuat) )?", "", s)
    return " / ".join(
        re.split(r"\[| \d+[.\d]* (?:mg|unt)| transdermal", p)[0]
        .strip()
        .replace(" hydrochloride", "")
        for p in s.split(" / ")
    )


def build(folder, key):
    db = duckdb.connect(config={"threads": 4})
    q = db.execute
    q("set enable_progress_bar=false")
    q("create table audit(source varchar, record_no bigint, reason varchar)")
    stats = {}
    # Validate the whole timestamp but use the written date, without UTC conversion.
    stamp_pattern = (
        "[0-9]{4}-[0-9]{2}-[0-9]{2}"
        "([Tt ]([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9]([.][0-9]+)?)?"
        "([Zz]|[+-]((0[0-9]|1[0-3]):?[0-5][0-9]|14:?00))?)?"
    )
    for t in ["patients", "conditions", "medications", "observations"]:
        db.read_csv(str(Path(folder) / (t + ".csv")), all_varchar=True).create_view(
            "raw", replace=True
        )
        patient = t == "patients"
        lab = t == "observations"
        date = "birthdate" if patient else "date" if lab else "start"
        pk = "id" if patient else "patient"
        fields = "" if patient else ",code,trim(description) as label"
        if lab:
            fields += """,case when lower(type)='text' then value end as category,try_cast(value as double) as val,units,lower(type) as kind,
        case when code='4548-4' then '%' when code='10834-0' then 'g/dL'
        when code in ('6768-6','1920-8','1742-6') then 'U/L'
        when code='33914-3' then 'mL/min/{1.73_m2}'
        else mode(units order by units) filter(where lower(type)='numeric') over(partition by code) end as target"""
        partition = "id" if patient else "r"
        q(f"""create or replace temp table stage as
        select row_number() over() as n, {pk} as ref,try_cast(left({date},10) as date) as dt,
        {date} as stamp, {partition} as original {fields} from raw r""")
        rules = (
            ""
            if patient
            else """when pid is null then 'unknown patient'
        when nullif(trim(code),'') is null or nullif(label,'') is null then 'missing concept'"""
        )
        if lab:
            rules += """ when kind is null or kind not in ('numeric','text') then 'invalid type'
        when kind='text' and nullif(trim(category),'') is null then 'missing text value'
        when kind='numeric' and (val is null or not isfinite(val)) then 'invalid number'
        when kind='numeric' and (units is null or (units<>target and not
        ((code='10834-0' and units='g/L') or (target='U/L' and units='[iU]/L')))) then 'unsupported unit'"""
        join = "" if patient else "left join mapping using(ref)"
        q(f"""create or replace temp table checked as select * exclude(original,stamp),
        case when nullif(trim(ref),'') is null then 'missing identifier'
        when dt is null or not regexp_full_match(stamp,'{stamp_pattern}') then 'invalid date'
        {rules}
        when row_number() over(partition by original order by dt is null,n)>1 then 'duplicate' end as reason
        from stage {join}""")
        q(
            "insert into audit select ?,n,reason from checked where reason is not null",
            [t],
        )
        stats[t] = {
            r or "accepted": v
            for r, v in q(
                "select reason,count(*) from checked group by reason"
            ).fetchall()
        }
        if patient:
            db.create_function(
                "tokenize_id",
                lambda x: hmac.new(key, x.encode(), hashlib.sha256).hexdigest(),
                ["VARCHAR"],
                "VARCHAR",
            )
            q(
                "create temp table mapping as select ref,tokenize_id(ref) pid,dt from checked where reason is null"
            )
            q("create table patients as select pid,dt as birth from mapping")
            q("alter table mapping drop column dt")
        else:
            extra = ""
            if lab:
                extra = """,kind,category,case when kind='numeric' then target end as unit,
                case when kind='numeric' then if(code='10834-0' and units='g/L',val/10,val) end as reading"""
                stats[t]["units changed"] = q(
                    "select count(*) from checked where reason is null and kind='numeric' and units<>target"
                ).fetchone()[0]
            q(
                f"create table {t} as select pid,dt,code,label {extra} from checked where reason is null"
            )
        q("drop table stage;drop table checked;drop view raw")
    q("drop table mapping")
    # Keyed patient tokens give repeatable offsets. Calendar predicates undo the shift internally.
    q("alter table patients add column displacement integer")
    q("""update patients set displacement =
          1 + (hash(pid) % 365)::integer""")
    q("update patients set birth=birth+displacement")
    for table in ("conditions", "observations", "medications"):
        q(
            f"update {table} set dt=dt+displacement from patients where {table}.pid=patients.pid"
        )
    db.create_function("ingredient", generic, ["VARCHAR"], "VARCHAR")
    q(
        "create table drugs as select distinct code,label,ingredient(label) as drug from medications"
    )
    q(
        "create table rx as select pid,dt,drug from medications join drugs using(code,label)"
    )
    return db, stats


def secret():
    p = Path.cwd() / ".cohortiq-key"
    if not p.exists():
        with os.fdopen(
            os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
        ) as f:
            f.write(os.urandom(32))
    return p.read_bytes()
