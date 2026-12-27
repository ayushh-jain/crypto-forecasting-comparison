"""Build the Power BI report from SQLite reporting views."""

import sqlite3
import pandas as pd
import argparse
import base64
import json
import subprocess
import tempfile
import uuid
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPORT = ROOT / "ForecastComparison.pbit"
PAGE_COUNT = 3
NAVY, TEAL, BLUE, WHITE = "#1B2946", "#007373", "#534AB7", "#FFFFFF"
SOURCES = {
    "forecast_fact": "reports/predictions.csv",
    "market_daily": "reports/market_features.csv",
    "model_metrics": "reports/metrics.csv",
}
DIMENSIONS = {
    "Comparison": ["Asset", "Horizon", "Method"],
    "Forecasts": ["Coin", "Days", "Target"],
    "Risk": ["Currency", "Period"],
}
VIEWS = list(DIMENSIONS)
USD = "$#,0.00"
PCT = "0.00%"


def forecast(column):
    return (
        f"""VAR a = IF(ISFILTERED('Forecasts'[Coin]), SELECTEDVALUE('Forecasts'[Coin]), "BTC")
    VAR h = IF(ISFILTERED('Forecasts'[Days]), SELECTEDVALUE('Forecasts'[Days]), 1)
    RETURN CALCULATE(SELECTEDVALUE('Forecasts'[{column}]), 'Forecasts'[Coin]=a, 'Forecasts'[Days]=h)""",
        USD,
    )


def risk(column, agg):
    return (
        f"""VAR a = IF(ISFILTERED('Risk'[Currency]), SELECTEDVALUE('Risk'[Currency]), "BTC")
    RETURN CALCULATE({agg}('Risk'[{column}]),'Risk'[Currency]=a)""",
        PCT,
    )


MEASURES = {
    "Comparison": {
        "Mean MAPE": ("AVERAGE('Comparison'[RelativeError])", PCT),
        "Mean skill": ("AVERAGE('Comparison'[Improvement])", "+0.00%;-0.00%;0.00%"),
        "MAE": ("SELECTEDVALUE('Comparison'[AbsError])", USD),
        "RMSE": ("SELECTEDVALUE('Comparison'[RootError])", USD),
        "Rank": ("SELECTEDVALUE('Comparison'[Position])", "0"),
        "Assets": ("DISTINCTCOUNT('Comparison'[Asset])", "0"),
        "Methods": ("DISTINCTCOUNT('Comparison'[Method])", "0"),
        "Forecast count": ("SUM('Comparison'[Cases])", "#,0"),
        "Naive wins": (
            """COALESCE(CALCULATE(COUNTROWS('Comparison'),'Comparison'[Position]=1,'Comparison'[Method]="Naive"),0)""",
            "0",
        ),
    },
    "Forecasts": {
        "Actual": forecast("Observed"),
        "Naive": forecast("LastPrice"),
        "SVR": forecast("SvrPrice"),
        "SARIMA": forecast("ArimaPrice"),
        "Prophet": forecast("ProphetPrice"),
    },
    "Risk": {
        "Monthly volatility": risk("Volatility", "AVERAGE"),
        "Worst drawdown": risk("Trough", "MIN"),
    },
}


def uid(key):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, REPORT.stem + "/" + key))


def save(folder, file, obj):
    folder.mkdir(exist_ok=True, parents=True)
    (folder / file).write_text(
        json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def extract():
    """Run the report views on the versioned analytical outputs."""
    with sqlite3.connect(":memory:") as conn:
        for table_name, file_name in SOURCES.items():
            pd.read_csv(ROOT / file_name, keep_default_na=False, na_values=[""]).to_sql(
                table_name, conn, index=False
            )
        conn.executescript((ROOT / "report.sql").read_text(encoding="utf-8"))
        tables = {}
        for name in VIEWS:
            cursor = conn.execute(f'SELECT * FROM "{name}"')
            rows = [list(r) for r in cursor]
            fields = [c[0] for c in cursor.description]
            if not rows or any(v is None for row in rows for v in row):
                raise ValueError("Missing values in " + name)
            tables[name] = (fields, rows)
    return tables


def inputs():
    return {k: rows for k, (_, rows) in extract().items()}


def table(name, fields, rows):
    # Power Query supports inline rows via a compressed JSON array.
    data = json.dumps(rows, separators=(",", ":"), ensure_ascii=False).encode()
    payload = base64.b64encode(zlib.compress(data, 9)[2:-4]).decode()
    columns = []
    types = []
    for col, kind in fields:
        columns.append(
            dict(
                name=col,
                dataType=kind,
                sourceColumn=col,
                summarizeBy="none",
                isHidden=col not in DIMENSIONS[name],
            )
        )
        types.append(
            '{"'
            + col
            + '", '
            + {"string": "type text", "int64": "Int64.Type", "double": "type number"}[
                kind
            ]
            + "}"
        )
    labels = ", ".join('"' + c + '"' for c, t in fields)
    expression = [
        "let",
        f'    Rows = Json.Document(Binary.Decompress(Binary.FromText("{payload}", BinaryEncoding.Base64), Compression.Deflate)),',
        "    Source = Table.FromRows(Rows, {" + labels + "}),",
        "    Typed = Table.TransformColumnTypes(Source, {"
        + ", ".join(types)
        + '}, "en-GB")',
        "in",
        "    Typed",
    ]
    return dict(
        name=name,
        columns=columns,
        partitions=[
            dict(name=name, mode="import", source=dict(type="m", expression=expression))
        ],
    )


def database():
    tables = []
    values = extract()
    for name, (names, rows) in values.items():
        types = {int: "int64", str: "string", float: "double"}
        fields = [(field, types[type(value)]) for field, value in zip(names, rows[0])]
        entity = table(name, fields, rows)
        entity["measures"] = [
            dict(name=title, expression=dax, formatString=fmt)
            for title, (dax, fmt) in MEASURES[name].items()
        ]
        tables.append(entity)
    return dict(
        name=uid("database"),
        compatibilityLevel=1565,
        model=dict(
            culture="en-GB",
            sourceQueryCulture="en-GB",
            defaultPowerBIDataSourceVersion="powerBI_V3",
            tables=tables,
            annotations=[dict(name="__PBI_TimeIntelligenceEnabled", value="0")],
        ),
    )


def locate(field):
    matches = [
        name for name in VIEWS if field in MEASURES[name] or field in DIMENSIONS[name]
    ]
    (entity,) = matches
    return entity


def lit(value):
    if isinstance(value, bool):
        v = str(value).lower()
    elif isinstance(value, int):
        v = str(value) + "D"
    else:
        v = "'" + value.replace("'", "''") + "'"
    return {"expr": {"Literal": {"Value": v}}}


def color(hexcode):
    return {"solid": {"color": lit(hexcode)}}


def props(**kw):
    return [{"properties": kw}]


def query(roles, order=None):
    sources = {name: "t" + str(n) for n, name in enumerate(VIEWS)}
    select = []
    used = {}
    expressions = {}
    projections = {}
    for role, fields in roles.items():
        projections[role] = []
        for field in fields:
            entity = locate(field)
            used[entity] = sources[entity]
            ref = entity + "." + field
            expr = {
                "Measure" if field in MEASURES[entity] else "Column": {
                    "Expression": {"SourceRef": {"Source": used[entity]}},
                    "Property": field,
                }
            }
            expressions[field] = expr
            select.append(dict(**expr, Name=ref, NativeReferenceName=field))
            item = dict(queryRef=ref)
            if role == "Category" or (field in DIMENSIONS[entity] and len(fields) == 1):
                item["active"] = True
            projections[role].append(item)
    q = dict(
        Version=2,
        From=[dict(Name=v, Entity=k, Type=0) for k, v in used.items()],
        Select=select,
    )
    if order:
        q["OrderBy"] = [dict(Direction=order[1], Expression=expressions[order[0]])]
    return dict(projections=projections, prototypeQuery=q)


class Page:
    def __init__(self, root, index, title, heading, caption):
        self.path = root / "sections" / str(index)
        self.index = index
        self.n = 0
        save(
            self.path,
            "section.json",
            dict(
                name="ReportSection" + uid(title).replace("-", "")[:20],
                displayName=title,
                ordinal=index,
                width=1280,
                height=760,
                displayOption=1,
            ),
        )
        save(self.path, "filters.json", [])
        save(
            self.path,
            "config.json",
            dict(
                objects=dict(
                    background=props(color=color("#EEF4F6"), transparency=lit(0))
                )
            ),
        )
        self.text(20, 14, 1240, 82, heading, caption)

    def visual(
        self, kind, x, y, w, h, title="", roles=None, order=None, objects=None, bg=WHITE
    ):
        self.n += 1
        path = self.path / "visualContainers" / f"{self.n:03}"
        pos = dict(x=x, y=y, z=1000 * self.n, width=w, height=h, tabOrder=self.n * 1000)
        vc = dict(
            background=props(show=lit(True), color=color(bg), transparency=lit(0))
        )
        if title:
            vc["title"] = props(
                show=lit(True),
                text=lit(title),
                fontColor=color(NAVY),
                fontSize=lit(12),
                alignment=lit("center"),
            )
        visual = dict(
            visualType=kind,
            drillFilterOtherVisuals=True,
            objects=objects or {},
            vcObjects=vc,
        )
        if roles:
            visual.update(query(roles, order))
        save(path, "visualContainer.json", pos)
        save(
            path,
            "config.json",
            dict(
                name=uid(f"page{self.index}visual{self.n}").replace("-", "")[:20],
                layouts=[dict(id=0, position=pos)],
                singleVisual=visual,
            ),
        )
        save(path, "filters.json", [])

    def text(self, x, y, w, h, heading, caption):
        paragraphs = [
            dict(
                textRuns=[
                    dict(
                        value=line,
                        textStyle=dict(fontSize=size, color=ink, fontFamily="Segoe UI"),
                    )
                ]
            )
            for line, size, ink in [
                (heading, "19pt", WHITE),
                (caption, "11pt", "#C6EAE8"),
            ]
        ]
        self.visual(
            "textbox",
            x,
            y,
            w,
            h,
            objects=dict(general=props(paragraphs=paragraphs)),
            bg=NAVY,
        )

    def cards(self, y, fields):
        for i, (label, field) in enumerate(fields):
            self.visual(
                "card",
                20 + 313 * i,
                y,
                301,
                100,
                label,
                dict(Values=[field]),
                objects=dict(
                    labels=props(
                        fontSize=lit(24), color=color(TEAL), labelDisplayUnits=lit(1)
                    ),
                    categoryLabels=props(show=lit(False)),
                ),
            )

    def chart(self, x, y, h, label, axis, measures, kind="lineChart", sort=None):
        series = [
            dict(
                properties=dict(fill=color(ink)),
                selector=dict(metadata=locate(field) + "." + field),
            )
            for field, ink in zip(
                measures, [TEAL, BLUE, "#BC591C", "#845597", "#72808E"]
            )
        ]
        self.visual(
            kind,
            x,
            y,
            614,
            h,
            label,
            dict(Category=[axis], Y=measures),
            sort or (axis, 1),
            dict(
                dataPoint=series,
                legend=props(show=lit(len(measures) > 1), position=lit("Top")),
                categoryAxis=props(showAxisTitle=lit(False)),
                valueAxis=props(showAxisTitle=lit(False)),
            ),
        )

    def grid(self, y, h, label, fields, order):
        self.visual(
            "tableEx",
            20,
            y,
            1240,
            h,
            label,
            dict(Values=fields),
            order,
            dict(
                total=props(totals=lit(False)),
                columnHeaders=props(
                    fontColor=color(WHITE), backColor=color(NAVY), fontSize=lit(10)
                ),
                values=props(fontSize=lit(10)),
                grid=props(rowPadding=lit(2)),
            ),
        )

    def slicer(self, x, w, field):
        self.visual(
            "slicer",
            x,
            106,
            w,
            80,
            roles=dict(Values=[field]),
            objects=dict(
                data=props(mode=lit("Dropdown")),
                general=props(selfFilterEnabled=lit(True)),
                selection=props(
                    singleSelect=lit(
                        field in ("Coin", "Days", "Currency", "Brand", "Shift")
                    )
                ),
            ),
        )


def project(root):
    save(
        root,
        ".pbixproj.json",
        dict(version="0.10", settings=dict(model=dict(serializationMode="Raw"))),
    )
    (root / "Version.txt").write_text("1.28")
    save(
        root,
        "ReportMetadata.json",
        dict(Version=5, AutoCreatedRelationships=[], CreatedFrom="Desktop"),
    )
    save(
        root,
        "ReportSettings.json",
        dict(
            Version=1,
            ReportSettings=dict(IsRelationshipAutodetectionEnabled=False),
            QueriesSettings=dict(
                TypeDetectionEnabled=True, RelationshipImportEnabled=False
            ),
        ),
    )
    save(root / "Model", "database.json", database())
    report = root / "Report"
    save(
        report,
        "report.json",
        dict(
            id=0,
            layoutOptimization=0,
            resourcePackages=[],
            pods=[],
            publicCustomVisuals=[],
        ),
    )
    save(
        report,
        "config.json",
        dict(
            version="5.59",
            activeSectionIndex=0,
            defaultDrillFilterOtherVisuals=True,
            settings=dict(
                useStylableVisualContainerHeader=True, useNewFilterPaneExperience=True
            ),
        ),
    )
    save(report, "filters.json", [])
    p = Page(
        report,
        0,
        "Model comparison",
        "Forecast errors   /   Can fitted models beat the last price?",
        "2024 targets    •    52 weekly origins per asset and horizon    •    Mean percentages weight each asset and horizon equally. Horizons are in days.",
    )
    p.slicer(20, 614, "Asset")
    p.slicer(646, 614, "Horizon")
    p.cards(
        198,
        [
            ("Assets", "Assets"),
            ("Methods", "Methods"),
            ("Forecasts", "Forecast count"),
            ("Naive MAPE wins", "Naive wins"),
        ],
    )
    p.chart(
        20,
        310,
        232,
        "Mean absolute percentage error   /   Lower is better",
        "Method",
        ["Mean MAPE"],
        "clusteredBarChart",
        ("Mean MAPE", 1),
    )
    p.chart(
        646,
        310,
        232,
        "MAE skill vs naive   /   Positive beats naive",
        "Method",
        ["Mean skill"],
        "clusteredBarChart",
        ("Mean skill", 2),
    )
    p.grid(
        554,
        192,
        "Rank by MAPE within asset and horizon   •   MAE and RMSE in USD",
        [
            "Asset",
            "Horizon",
            "Method",
            "Rank",
            "Mean MAPE",
            "Mean skill",
            "MAE",
            "RMSE",
        ],
        ("Rank", 1),
    )
    p = Page(
        report,
        1,
        "Forecast paths",
        "Matched targets   /   How closely did forecasts track prices?",
        "Select one coin and a horizon in days. Cleared filters show BTC and one day. All prices are USD reference rates at matched weekly targets.",
    )
    p.slicer(20, 614, "Coin")
    p.slicer(646, 614, "Days")
    p.chart(
        20,
        198,
        310,
        "Actual price, naive and SVR",
        "Target",
        ["Actual", "Naive", "SVR"],
    )
    p.chart(
        646,
        198,
        310,
        "Actual price, SARIMA and Prophet",
        "Target",
        ["Actual", "SARIMA", "Prophet"],
    )
    p.grid(
        520,
        226,
        "Weekly targets   •   Use matching dates for model comparisons",
        ["Target", "Actual", "Naive", "SVR", "SARIMA", "Prophet"],
        ("Target", 1),
    )
    p = Page(
        report,
        2,
        "Market risk",
        "Historical risk   /   Volatility and drawdowns",
        "January 2020 to December 2024    •    Choose one currency. Cleared filters show BTC. Drawdowns use the running high since the start of the sample.",
    )
    p.slicer(20, 1240, "Currency")
    p.chart(
        20,
        198,
        310,
        "Monthly mean of annualised 30-day volatility",
        "Period",
        ["Monthly volatility"],
    )
    p.chart(
        646, 198, 310, "Worst drawdown within each month", "Period", ["Worst drawdown"]
    )
    p.grid(
        520,
        226,
        "Monthly history   •   Rolling volatility excludes days without a complete 30-day window",
        ["Period", "Monthly volatility", "Worst drawdown"],
        ("Period", 2),
    )


def order_pages(path):
    """Align the initial page index with the report order on all filesystems."""
    with zipfile.ZipFile(path) as archive:
        parts = [(info, archive.read(info)) for info in archive.infolist()]
    with zipfile.ZipFile(path, "w") as archive:
        for info, data in parts:
            if info.filename == "Report/Layout":
                layout = json.loads(data.decode("utf-16-le").lstrip("\ufeff"))
                layout["sections"].sort(key=lambda s: s["ordinal"])
                for page in layout["sections"]:
                    page["visualContainers"].sort(key=lambda v: v["tabOrder"])
                data = json.dumps(
                    layout, ensure_ascii=False, separators=(",", ":")
                ).encode("utf-16-le")
            archive.writestr(info, data)


def validate(path):
    """Check the packaged data, layout, visual bindings and page order."""
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        read = lambda name: json.loads(
            z.read(name).decode("utf-16-le").lstrip("\ufeff")
        )
        model = read("DataModelSchema")["model"]
        pages = read("Report/Layout")["sections"]
    expected = inputs()
    assert {t["name"] for t in model["tables"]} == set(expected)
    fields = set()
    for t in model["tables"]:
        expr = t["partitions"][0]["source"]["expression"]
        m_code = " ".join(expr) if isinstance(expr, list) else expr
        payload = m_code.split('Binary.FromText("')[1].split('"')[0]
        assert (
            json.loads(zlib.decompress(base64.b64decode(payload), -15))
            == expected[t["name"]]
        )
        fields.update(
            t["name"] + "." + v["name"] for v in t["columns"] + t.get("measures", [])
        )
    assert [p["ordinal"] for p in pages] == list(range(PAGE_COUNT))
    for page in pages:
        assert len(page["visualContainers"]) >= 4
        previous = []
        for v in page["visualContainers"]:
            x, y = v["x"], v["y"]
            right, bottom = x + v["width"], y + v["height"]
            assert 0 <= x < right <= page["width"] and 0 <= y < bottom <= page["height"]
            assert all(
                right <= left or x >= r or bottom <= top or y >= b
                for left, top, r, b in previous
            )
            previous.append((x, y, right, bottom))
            visual = json.loads(v["config"])["singleVisual"]
            if visual["visualType"] != "textbox":
                refs = {
                    r["queryRef"]
                    for group in visual["projections"].values()
                    for r in group
                }
                assert (
                    refs == {s["Name"] for s in visual["prototypeQuery"]["Select"]}
                    and refs <= fields
                )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--compiler", default="pbi-tools.core")
    p.add_argument(
        "--check",
        action="store_true",
        help="Verify the committed template against SQL outputs",
    )
    args = p.parse_args()
    if not args.check:
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            project(Path(folder))
            target = Path(folder) / "out.pbit"
            subprocess.run(
                [
                    args.compiler,
                    "compile",
                    Path(folder).name,
                    str(target.relative_to(ROOT)),
                    "PBIT",
                    "true",
                ],
                cwd=ROOT,
                check=True,
            )
            order_pages(target)
            validate(target)
            target.replace(REPORT)
    validate(REPORT)
    print("Validated", REPORT.name, "against SQL views")
