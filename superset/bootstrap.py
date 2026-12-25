"""Superset-də bağlantı, dataset, qrafik və dashboard yaradır. Təkrar salınanda mövcud obyektləri yeniləyir."""
import json
import os

import requests

BASE = os.environ.get("SUPERSET_URL", "http://superset:8088")
BLUE, ORANGE = "#257de0", "#f47230"
SLUG = "bank"

s = requests.Session()


def api(method, path, **kw):
    r = s.request(method, f"{BASE}/api/v1/{path}", timeout=60, **kw)
    if not r.ok:
        raise SystemExit(f"{method} {path}: {r.status_code} {r.text[:500]}")
    return r.json()


def login():
    token = api("POST", "security/login", json={
        "username": os.environ["SUPERSET_ADMIN_USER"], "password": os.environ["SUPERSET_ADMIN_PASSWORD"],
        "provider": "db", "refresh": False})["access_token"]
    s.headers["Authorization"] = f"Bearer {token}"
    s.headers["X-CSRFToken"] = api("GET", "security/csrf_token/")["result"]
    s.headers["Referer"] = BASE


def upsert(kind, name_field, payload, create_only=()):
    """Ada görə tapır: varsa PUT, yoxdursa POST. id qaytarır."""
    found = api("GET", f"{kind}/", params={"q": json.dumps(
        {"filters": [{"col": name_field, "opr": "eq", "value": payload[name_field]}]})})["result"]
    if found:
        api("PUT", f"{kind}/{found[0]['id']}", json={k: v for k, v in payload.items() if k not in create_only})
        return found[0]["id"]
    return api("POST", f"{kind}/", json=payload)["id"]


def metric(sql, label):
    return {"expressionType": "SQL", "sqlExpression": sql, "label": label, "optionName": f"m_{label}", "hasCustomLabel": True}


def where(sql):
    return {"expressionType": "SQL", "clause": "WHERE", "sqlExpression": sql, "filterOptionName": f"f_{abs(hash(sql))}"}


def in_range(col):
    return {"expressionType": "SIMPLE", "clause": "WHERE", "subject": col, "operator": "TEMPORAL_RANGE", "comparator": "No filter"}


COMPLETED = where("status = 'completed'")
TX_TIME, LOAN_TIME = in_range("transaction_at"), in_range("due_date")


def big_number(title, ds, m, filters, fmt):
    return title, ds, "big_number_total", {"metric": m, "adhoc_filters": filters, "y_axis_format": fmt, "header_font_size": 0.4}


def h_bar(title, ds, column, m, filters, axis_title, color=BLUE):
    return title, ds, "echarts_timeseries_bar", {
        "x_axis": column, "metrics": [m], "groupby": [], "adhoc_filters": filters, "orientation": "horizontal",
        "x_axis_sort": m["label"], "x_axis_sort_asc": True, "row_limit": 20, "show_legend": False, "show_value": True,
        "y_axis_format": "SMART_NUMBER", "y_axis_title": axis_title, "y_axis_title_margin": 30, "rich_tooltip": True,
        "truncateXAxis": False, "label_colors": {m["label"]: color}}


TURNOVER = metric("sum(amount_azn)", "Dövriyyə (AZN)")
DEBT = metric("sum(scheduled_amount)", "Gecikmiş məbləğ (AZN)")
# (başlıq, dataset, növ, parametrlər), dashboard sırası və eni (12 sütunluq tor)
ROWS = [
    (18, [
        (3, big_number("Dövriyyə, AZN", "v_transactions", TURNOVER, [COMPLETED, TX_TIME], ".3s")),
        (3, big_number("Tamamlanmış tranzaksiyalar", "v_transactions", metric("count()", "Say"), [COMPLETED, TX_TIME], ",d")),
        (3, big_number("Aktiv müştərilər", "v_transactions", metric("uniqExact(customer_id)", "Müştəri"), [COMPLETED, TX_TIME], ",d")),
        (3, big_number("Gecikmiş kredit ödənişləri, AZN", "v_loan_payments", DEBT,
                       [where("payment_status = 'gecikmədə'"), LOAN_TIME], ".3s")),
    ]),
    (50, [
        (12, ("Aylıq dövriyyə: daxil olan və çıxan (tam aylar)", "v_transactions", "echarts_timeseries_line", {
            "x_axis": "transaction_at", "time_grain_sqla": "P1M", "metrics": [TURNOVER], "groupby": ["istiqamet"],
            "adhoc_filters": [COMPLETED, TX_TIME, where(
                "transaction_at < toStartOfMonth(now('Asia/Baku')) AND transaction_at >= toStartOfMonth(now('Asia/Baku')) - INTERVAL 23 MONTH")],
            "row_limit": 1000, "show_legend": True, "y_axis_format": "SMART_NUMBER", "y_axis_title": "AZN",
            "y_axis_title_margin": 40, "x_axis_time_format": "%m.%Y", "rich_tooltip": True, "tooltipTimeFormat": "%m.%Y",
            "label_colors": {"Daxil olan": BLUE, "Çıxan": ORANGE}})),
    ]),
    (56, [
        (6, h_bar("Filial üzrə dövriyyə", "v_transactions", "branch_name", TURNOVER, [COMPLETED, TX_TIME], "AZN")),
        (6, h_bar("Tranzaksiya növləri üzrə dövriyyə", "v_transactions", "transaction_type_name", TURNOVER, [COMPLETED, TX_TIME], "AZN")),
    ]),
    (44, [
        (6, h_bar("Seqment üzrə müştəri başına dövriyyə", "v_transactions", "customer_segment",
                  metric("sum(amount_azn) / uniqExact(customer_id)", "AZN / müştəri"), [COMPLETED, TX_TIME], "AZN")),
        (6, h_bar("Gecikmiş kredit ödənişləri, gecikmə müddəti üzrə", "v_loan_payments", "gecikme", DEBT,
                  [where("payment_status = 'gecikmədə'"), LOAN_TIME], "AZN")),
    ]),
]
COLUMNS = {  # hesablanan sütunlar
    "v_transactions": [("istiqamet", "if(direction = 'C', 'Daxil olan', 'Çıxan')")],
    "v_loan_payments": [("gecikme", "multiIf(days_late <= 30, '1-30 gün', days_late <= 90, '31-90 gün', '90+ gün')")],
}


def make_dataset(db_id, table, time_col):
    ds = upsert("dataset", "table_name", {"database": db_id, "schema": "dwh", "table_name": table}, create_only=("database", "schema", "table_name"))
    api("PUT", f"dataset/{ds}/refresh")
    cols = api("GET", f"dataset/{ds}")["result"]["columns"]
    calc = dict(COLUMNS[table])
    keep = [{k: c.get(k) for k in ("id", "column_name", "type", "expression", "is_dttm", "groupby", "filterable")}
            for c in cols if c["column_name"] not in calc]
    old = {c["column_name"]: c["id"] for c in cols}
    for name, expr in calc.items():
        keep.append({**({"id": old[name]} if name in old else {}), "column_name": name, "expression": expr,
                     "type": "String", "groupby": True, "filterable": True, "is_dttm": False})
    api("PUT", f"dataset/{ds}", json={"columns": keep, "main_dttm_col": time_col})
    return ds


def native_filter(fid, name, ftype, targets):
    return {"id": f"NATIVE_FILTER-{fid}", "name": name, "filterType": ftype, "type": "NATIVE_FILTER", "targets": targets,
            "controlValues": {"multiSelect": True, "enableEmptyFilter": False, "searchAllOptions": False, "inverseSelection": False},
            "defaultDataMask": {"extraFormData": {}, "filterState": {}, "ownState": {}}, "cascadeParentIds": [],
            "scope": {"rootPath": ["ROOT_ID"], "excluded": []}, "description": ""}


def main():
    login()
    uri = f"clickhousedb://{os.environ['CLICKHOUSE_BI_USER']}:{os.environ['CLICKHOUSE_BI_PASSWORD']}@clickhouse:8123/dwh"
    db_id = upsert("database", "database_name", {"database_name": "Bank DWH", "sqlalchemy_uri": uri, "expose_in_sqllab": True})
    datasets = {"v_transactions": make_dataset(db_id, "v_transactions", "transaction_at"),
                "v_loan_payments": make_dataset(db_id, "v_loan_payments", "due_date")}

    pos = {"DASHBOARD_VERSION_KEY": "v2", "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
           "GRID_ID": {"type": "GRID", "id": "GRID_ID", "children": [], "parents": ["ROOT_ID"]},
           "HEADER_ID": {"type": "HEADER", "id": "HEADER_ID", "meta": {"text": "Bank icmalı"}}}
    charts, colors = [], {}
    for i, (height, items) in enumerate(ROWS):
        row = f"ROW-{i}"
        pos["GRID_ID"]["children"].append(row)
        pos[row] = {"type": "ROW", "id": row, "children": [], "parents": ["ROOT_ID", "GRID_ID"],
                    "meta": {"background": "BACKGROUND_TRANSPARENT"}}
        for j, (width, (title, ds, viz, params)) in enumerate(items):
            colors.update(params.pop("label_colors", {}))
            params = {**params, "viz_type": viz, "datasource": f"{datasets[ds]}__table"}
            cid = upsert("chart", "slice_name", {"slice_name": title, "viz_type": viz, "datasource_id": datasets[ds],
                                                 "datasource_type": "table", "params": json.dumps(params, ensure_ascii=False)})
            charts.append(cid)
            key = f"CHART-{i}-{j}"
            pos[row]["children"].append(key)
            pos[key] = {"type": "CHART", "id": key, "children": [], "parents": ["ROOT_ID", "GRID_ID", row],
                        "meta": {"chartId": cid, "width": width, "height": height, "sliceName": title}}

    meta = {"label_colors": colors, "cross_filters_enabled": True, "native_filter_configuration": [
        native_filter("time", "Dövr", "filter_time", [{}]),
        native_filter("branch", "Filial", "filter_select", [{"datasetId": datasets["v_transactions"], "column": {"name": "branch_name"}}]),
    ]}
    dash = upsert("dashboard", "dashboard_title", {
        "dashboard_title": "Bank icmalı", "slug": SLUG, "published": True,
        "position_json": json.dumps(pos, ensure_ascii=False), "json_metadata": json.dumps(meta, ensure_ascii=False)})
    for cid in charts:
        api("PUT", f"chart/{cid}", json={"dashboards": [dash]})
    print(f"Dashboard hazırdır: http://localhost:8088/superset/dashboard/{SLUG}/")


main()
