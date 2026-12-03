"""Build the tenant-wide Grafana dashboards (folder "Tenant").

    python3 tools/dashboards.py > manifests/monitoring/dashboards.yaml

Edit here and regenerate, not there. Apps keep their own dashboards beside their manifests; these cover what no single
app owns: everything at a glance, any one namespace, the public sites, all logs, Argo CD and the logs/traces pipeline.
Sources: kube-state-metrics, the site probes (manifests/monitoring/sites.yaml), CloudNativePG, Argo CD, Loki, Tempo,
Alloy. There is no container CPU or memory here (apps/monitoring.yaml says why).
"""
import json

PROM = {"type": "prometheus", "uid": "prometheus"}
LOKI = {"type": "loki", "uid": "loki"}
RATE = "[$__rate_interval]"
RANGE = "[$__range]"
STEP = "[$__interval]"
OK_BAD = [{"color": "green", "value": None}, {"color": "red", "value": 1}]
OK_WARN = [{"color": "green", "value": None}, {"color": "orange", "value": 1}]
BAD_OK = [{"color": "red", "value": None}, {"color": "green", "value": 1}]
BLUE = [{"color": "blue", "value": None}]
UP_DOWN = [{"type": "value", "options": {"0": {"text": "Down", "color": "red"}, "1": {"text": "Up", "color": "green"}}}]


class Board:
    def __init__(self, uid, title, description, variables=(), time="now-6h"):
        self.uid, self.title, self.description, self.variables, self.time = uid, title, description, list(variables), time
        self.panels, self.y, self.n = [], 0, 0

    def _add(self, kind, title, source, x, w, h, targets, defaults=None, options=None, description=None, **extra):
        self.n += 1
        p = {"id": self.n, "type": kind, "title": title, "datasource": source, "gridPos": {"x": x, "y": self.y, "w": w, "h": h},
             "targets": targets, "fieldConfig": {"defaults": defaults or {}, "overrides": extra.pop("overrides", [])},
             "options": options or {}}
        if description:
            p["description"] = description
        p.update(extra)
        self.panels.append(p)

    def row(self, title):
        self.n += 1
        self.panels.append({"id": self.n, "type": "row", "title": title, "collapsed": False,
                            "gridPos": {"x": 0, "y": self.y, "w": 24, "h": 1}, "panels": []})
        self.y += 1

    def advance(self, h):
        self.y += h

    def stat(self, title, expr, x, w=4, h=4, unit="short", steps=BLUE, mappings=None, decimals=0, description=None, loki=False):
        source = LOKI if loki else PROM
        t = {"datasource": source, "expr": expr, "refId": "A"}
        t.update({"queryType": "instant"} if loki else {"instant": True, "range": False})
        self._add("stat", title, source, x, w, h, [t],
                  {"unit": unit, "decimals": decimals, "noValue": "0", "color": {"mode": "thresholds"},
                   "thresholds": {"mode": "absolute", "steps": steps}, "mappings": mappings or []},
                  {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}, "colorMode": "value",
                   "graphMode": "none", "textMode": "auto"}, description)

    def series(self, title, exprs, x, w, h=8, unit="short", stack=False, description=None, loki=False, maximum=None):
        source = LOKI if loki else PROM
        targets = []
        for i, (expr, legend) in enumerate(exprs):
            t = {"datasource": source, "expr": expr, "legendFormat": legend, "refId": "ABCDEFGH"[i]}
            t.update({"queryType": "range"} if loki else {"range": True})
            targets.append(t)
        custom = {"drawStyle": "bars" if loki else "line", "lineWidth": 0 if loki else 1, "showPoints": "never",
                  "fillOpacity": 60 if loki else (25 if stack else 8), "stacking": {"mode": "normal" if stack else "none", "group": "A"}}
        defaults = {"unit": unit, "min": 0, "custom": custom, "color": {"mode": "palette-classic"}}
        if maximum is not None:
            defaults["max"] = maximum
        self._add("timeseries", title, source, x, w, h, targets, defaults,
                  {"legend": {"displayMode": "list", "placement": "bottom", "showLegend": True, "calcs": []},
                   "tooltip": {"mode": "multi", "sort": "desc"}}, description)

    def table(self, title, columns, x, w, h, by, description=None, loki=False, sort=None, overrides=None, hide=()):
        """columns: (name, expr, unit) each an instant query grouped by the same labels `by` ({label: heading})."""
        source = LOKI if loki else PROM
        targets, rename, over = [], dict(by), list(overrides or [])
        for i, (name, expr, unit) in enumerate(columns):
            ref = "ABCDEFGH"[i]
            t = {"datasource": source, "expr": expr, "refId": ref}
            t.update({"queryType": "instant"} if loki else {"instant": True, "range": False, "format": "table"})
            targets.append(t)
            rename[f"Value #{ref}"] = name
            over.append({"matcher": {"id": "byName", "options": name}, "properties": [{"id": "unit", "value": unit}]})
        exclude = {"Time": True, **{label: True for label in hide}}
        self._add("table", title, source, x, w, h, targets, {"custom": {"align": "auto", "filterable": True}},
                  {"showHeader": True, "cellHeight": "sm", "footer": {"show": False}}, description, overrides=over,
                  transformations=[{"id": "merge", "options": {}},
                                   {"id": "organize", "options": {"excludeByName": exclude, "renameByName": rename}},
                                   {"id": "sortBy", "options": {"sort": [{"field": sort or columns[0][0], "desc": True}]}}])

    def logs(self, title, expr, x, w, h, description=None):
        self._add("logs", title, LOKI, x, w, h,
                  [{"datasource": LOKI, "expr": expr, "refId": "A", "queryType": "range", "maxLines": 300}], None,
                  {"showTime": True, "wrapLogMessage": True, "prettifyLogMessage": False, "enableLogDetails": True,
                   "sortOrder": "Descending", "dedupStrategy": "none", "showLabels": False}, description)

    def json(self):
        return {
            "uid": self.uid, "title": self.title, "description": self.description, "tags": ["tenant"],
            "schemaVersion": 41, "version": 1, "editable": True, "graphTooltip": 1, "timezone": "browser", "refresh": "1m",
            "time": {"from": self.time, "to": "now"}, "timepicker": {},
            "annotations": {"list": [{"builtIn": 1, "datasource": {"type": "grafana", "uid": "-- Grafana --"}, "enable": True,
                                      "hide": True, "iconColor": "rgba(0, 211, 255, 1)", "name": "Annotations & Alerts",
                                      "type": "dashboard"}]},
            "links": [{"type": "dashboards", "tags": ["tenant"], "title": "Tenant", "asDropdown": True, "icon": "external link"}],
            "templating": {"list": self.variables}, "panels": self.panels,
        }


def prom_var(name, label, query, multi=True):
    return {"name": name, "label": label, "type": "query", "datasource": PROM, "query": {"query": query, "refId": "v"},
            "definition": query, "includeAll": multi, "multi": multi, "allValue": ".+", "sort": 1, "refresh": 2, "hide": 0,
            "current": {"text": "All", "value": "$__all"} if multi else {}}


def loki_var(name, label, key, stream=""):
    return {"name": name, "label": label, "type": "query", "datasource": LOKI, "query": {"type": 1, "label": key, "stream": stream},
            "definition": "", "includeAll": True, "multi": True, "allValue": ".+", "refresh": 2, "hide": 0,
            "current": {"text": "All", "value": "$__all"}}


def textbox(name, label):
    return {"name": name, "label": label, "type": "textbox", "query": "", "current": {"text": "", "value": ""},
            "options": [{"selected": True, "text": "", "value": ""}], "hide": 0}


NOT_READY = 'sum by (namespace) (kube_pod_status_ready{condition="false"} * on (namespace, pod) group_left() (kube_pod_status_phase{phase="Running"} == 1))'
LINK_APP = [{"id": "links", "value": [{"title": "Open this namespace", "url": "/d/tenant-app/app?var-namespace=${__value.raw}"}]}]

# ── Overview ─────────────────────────────────────────────────────────────────
o = Board("tenant-overview", "Overview", "Everything in the tenant at a glance: sites, alerts, pods, databases, deploys and logs.")
o.row("Now")
o.stat("Sites down", "count(probe_success == 0) or vector(0)", 0, steps=OK_BAD,
       description="Public addresses the probe can't reach, of those listed on the Sites dashboard.")
o.stat("Alerts firing", 'count(ALERTS{alertstate="firing", alertname!="Watchdog"}) or vector(0)', 4, steps=OK_BAD)
o.stat("Pods not ready", f"sum({NOT_READY}) or vector(0)", 8, steps=OK_BAD)
o.stat("Restarts (24 h)", "sum(increase(kube_pod_container_status_restarts_total[24h])) or vector(0)", 12, steps=OK_WARN)
o.stat("Apps out of sync", 'count(argocd_app_info{sync_status!="Synced"}) or vector(0)', 16, steps=OK_WARN,
       description="Argo CD applications whose cluster state differs from git.")
o.stat("Apps not healthy", 'count(argocd_app_info{health_status!~"Healthy|"}) or vector(0)', 20, steps=OK_BAD)
o.advance(4)
o.stat("Scrape targets down", "count(up == 0) or vector(0)", 0, steps=OK_BAD)
o.stat("Databases down", "count(cnpg_collector_up == 0) or vector(0)", 4, steps=OK_BAD)
o.stat("Error lines (1 h)", 'sum(count_over_time({level="error"} [1h]))', 8, steps=OK_WARN, loki=True)
o.stat("Panics (24 h)", 'sum(count_over_time({namespace=~".+"} |= "panicked at" [24h]))', 12, steps=OK_BAD, loki=True)
o.stat("Certificate expires in", "min(probe_ssl_earliest_cert_expiry) - time()", 16, unit="s",
       steps=[{"color": "red", "value": None}, {"color": "orange", "value": 7 * 86400}, {"color": "green", "value": 21 * 86400}])
o.stat("Pods", 'count(kube_pod_status_phase{phase="Running"} == 1)', 20)
o.advance(4)

o.row("By namespace")
o.table("Namespaces", [
    ("Pods", 'count by (namespace) (kube_pod_status_phase{phase="Running"} == 1)', "short"),
    ("Not ready", f"{NOT_READY}", "short"),
    ("Restarts (24 h)", "sum by (namespace) (increase(kube_pod_container_status_restarts_total[24h]))", "short"),
    ("Deployments short", "sum by (namespace) (kube_deployment_status_replicas_unavailable)", "short"),
    ("Storage asked for", "sum by (namespace) (kube_persistentvolumeclaim_resource_requests_storage_bytes)", "bytes"),
    ("Memory limits", 'sum by (namespace) (kube_pod_container_resource_limits{resource="memory"})', "bytes"),
], 0, 14, 10, {"namespace": "Namespace"}, sort="Pods",
    overrides=[{"matcher": {"id": "byName", "options": "Namespace"}, "properties": LINK_APP}],
    description="Click a namespace for its pods, restarts and logs.")
o.table("Alerts firing", [("For", 'max by (alertname, namespace, severity) (ALERTS{alertstate="firing", alertname!="Watchdog"})', "short")],
        14, 10, 10, {"alertname": "Alert", "namespace": "Namespace", "severity": "Severity"}, hide=("For",))
o.advance(10)

o.row("Sites")
o.series("Up", [("min by (instance) (probe_success)", "{{instance}}")], 0, 12, h=7, maximum=1)
o.series("Time to answer", [("max by (instance) (probe_duration_seconds)", "{{instance}}")], 12, 12, h=7, unit="s")
o.advance(7)

o.row("Deploys and databases")
o.table("Argo CD applications", [("Apps", "max by (name, sync_status, health_status) (argocd_app_info)", "short")], 0, 12, 9,
        {"name": "Application", "sync_status": "Sync", "health_status": "Health"}, hide=("Apps",))
o.table("Databases", [
    ("Up", "max by (namespace) (cnpg_collector_up)", "short"),
    ("Size", "sum by (namespace) (cnpg_pg_database_size_bytes)", "bytes"),
    ("Connections", "sum by (namespace) (cnpg_backends_total)", "short"),
    ("Last backup", "time() - max by (namespace) (cnpg_collector_last_available_backup_timestamp > 0)", "s"),
], 12, 12, 9, {"namespace": "Namespace"}, sort="Size", description="Last backup is how long ago; empty means none is recorded.")
o.advance(9)

o.row("Logs")
o.series("Error lines by namespace", [(f'sum by (namespace) (count_over_time({{level="error"}} {STEP}))', "{{namespace}}")], 0, 12, loki=True, stack=True)
o.series("Warning lines by namespace", [(f'sum by (namespace) (count_over_time({{level="warn"}} {STEP}))', "{{namespace}}")], 12, 12, loki=True, stack=True)
o.advance(8)
o.logs("Latest errors, everywhere", '{level="error"} | line_format "{{.namespace}}/{{.app}}  {{__line__}}"', 0, 24, 10)
o.advance(10)

# ── App ──────────────────────────────────────────────────────────────────────
NSV = 'namespace="$namespace"'
a = Board("tenant-app", "App", "One namespace: its pods, restarts, storage, sites and logs. Works for every app, with or without metrics of its own.",
          [prom_var("namespace", "Namespace", "label_values(kube_pod_info, namespace)", multi=False), textbox("search", "Search logs")])
a.row("Now")
a.stat("Pods running", f'count(kube_pod_status_phase{{{NSV}, phase="Running"}} == 1) or vector(0)', 0)
a.stat("Not ready", f'sum(kube_pod_status_ready{{{NSV}, condition="false"}} * on (pod) group_left() (kube_pod_status_phase{{{NSV}, phase="Running"}} == 1)) or vector(0)', 4, steps=OK_BAD)
a.stat("Restarts (24 h)", f"sum(increase(kube_pod_container_status_restarts_total{{{NSV}}}[24h])) or vector(0)", 8, steps=OK_WARN)
a.stat("Deployments short", f"sum(kube_deployment_status_replicas_unavailable{{{NSV}}}) or vector(0)", 12, steps=OK_BAD)
a.stat("Alerts firing", f'count(ALERTS{{{NSV}, alertstate="firing"}}) or vector(0)', 16, steps=OK_BAD)
a.stat("Error lines (1 h)", 'sum(count_over_time({namespace="$namespace", level="error"} [1h]))', 20, steps=OK_WARN, loki=True)
a.advance(4)
a.row("Pods")
a.table("Pods", [
    ("Ready", f'max by (pod) (kube_pod_status_ready{{{NSV}, condition="true"}})', "short"),
    ("Restarts", f"sum by (pod) (kube_pod_container_status_restarts_total{{{NSV}}})", "short"),
    ("Age", f"time() - max by (pod) (kube_pod_start_time{{{NSV}}})", "s"),
    ("Memory limit", f'sum by (pod) (kube_pod_container_resource_limits{{{NSV}, resource="memory"}})', "bytes"),
], 0, 14, 9, {"pod": "Pod"}, sort="Age")
a.table("Last time a container stopped", [("n", f"max by (pod, container, reason) (kube_pod_container_status_last_terminated_reason{{{NSV}}})", "short")],
        14, 10, 9, {"pod": "Pod", "container": "Container", "reason": "Reason"}, hide=("n",),
        description="OOMKilled means the memory limit is too low.")
a.advance(9)
a.series("Restarts", [(f"sum by (pod) (increase(kube_pod_container_status_restarts_total{{{NSV}}}{RATE}))", "{{pod}}")], 0, 8, h=7, stack=True)
a.series("Pods ready", [(f'sum by (pod) (kube_pod_status_ready{{{NSV}, condition="true"}})', "{{pod}}")], 8, 8, h=7, stack=True)
a.table("Storage", [("Asked for", f"sum by (persistentvolumeclaim) (kube_persistentvolumeclaim_resource_requests_storage_bytes{{{NSV}}})", "bytes")],
        16, 8, 7, {"persistentvolumeclaim": "Volume claim"})
a.advance(7)
a.row("Scrapes and sites")
a.series("Scrape targets up", [(f"min by (job) (up{{{NSV}}})", "{{job}}")], 0, 8, h=7, maximum=1, description="Empty when nothing in this namespace is scraped.")
a.series("Sites up", [(f"min by (instance) (probe_success{{{NSV}}})", "{{instance}}")], 8, 8, h=7, maximum=1)
a.series("Sites: time to answer", [(f"max by (instance) (probe_duration_seconds{{{NSV}}})", "{{instance}}")], 16, 8, h=7, unit="s")
a.advance(7)
a.row("Logs")
a.series("Lines by level", [(f'sum by (level) (count_over_time({{namespace="$namespace"}} {STEP}))', "{{level}}")], 0, 12, loki=True, stack=True,
         description="Lines without a level are plain-text logs.")
a.series("Lines by app", [(f'sum by (app) (count_over_time({{namespace="$namespace"}} {STEP}))', "{{app}}")], 12, 12, loki=True, stack=True)
a.advance(8)
a.logs("Errors and warnings", '{namespace="$namespace", level=~"warn|error"} |~ "(?i)$search"', 0, 12, 11)
a.logs("All lines", '{namespace="$namespace"} |~ "(?i)$search" | line_format "{{.app}}  {{__line__}}"', 12, 12, 11)
a.advance(11)

# ── Sites ────────────────────────────────────────────────────────────────────
s = Board("tenant-sites", "Sites", "Every public address, fetched from inside the cluster every 30 seconds: through Traefik, the certificate and, where there is one, the sign-in gate.",
          [prom_var("site", "Site", "label_values(probe_success, instance)")], time="now-24h")
SITE = 'instance=~"$site"'
s.row("Now")
s.stat("Sites", f"count(probe_success{{{SITE}}})", 0)
s.stat("Down", f"count(probe_success{{{SITE}}} == 0) or vector(0)", 4, steps=OK_BAD)
s.stat("Slowest", f"max(probe_duration_seconds{{{SITE}}})", 8, unit="s", decimals=2,
       steps=[{"color": "green", "value": None}, {"color": "orange", "value": 1}, {"color": "red", "value": 5}])
s.stat("Certificate expires in", f"min(probe_ssl_earliest_cert_expiry{{{SITE}}}) - time()", 12, unit="s",
       steps=[{"color": "red", "value": None}, {"color": "orange", "value": 7 * 86400}, {"color": "green", "value": 21 * 86400}])
s.stat("Uptime (selected range)", f"avg(avg_over_time(probe_success{{{SITE}}}{RANGE}))", 16, unit="percentunit", decimals=3,
       steps=[{"color": "red", "value": None}, {"color": "orange", "value": 0.99}, {"color": "green", "value": 0.999}])
s.advance(4)
s.table("Sites", [
    ("Up", f"min by (instance, namespace) (probe_success{{{SITE}}})", "short"),
    ("Status", f"max by (instance, namespace) (probe_http_status_code{{{SITE}}})", "short"),
    ("Time to answer", f"max by (instance, namespace) (probe_duration_seconds{{{SITE}}})", "s"),
    ("Uptime", f"avg by (instance, namespace) (avg_over_time(probe_success{{{SITE}}}{RANGE}))", "percentunit"),
    ("Certificate left", f"min by (instance, namespace) (probe_ssl_earliest_cert_expiry{{{SITE}}}) - time()", "s"),
], 0, 24, 10, {"instance": "Address", "namespace": "Namespace"}, sort="Time to answer",
    description="A gated site answers 302 (the redirect to sign in) when it is healthy.")
s.advance(10)
s.series("Up", [(f"min by (instance) (probe_success{{{SITE}}})", "{{instance}}")], 0, 12, maximum=1)
s.series("Time to answer", [(f"max by (instance) (probe_duration_seconds{{{SITE}}})", "{{instance}}")], 12, 12, unit="s")
s.advance(8)
s.series("Where the time goes", [(f"avg by (phase) (probe_http_duration_seconds{{{SITE}}})", "{{phase}}")], 0, 12, unit="s", stack=True,
         description="resolve = DNS, connect = TCP, tls = handshake, processing = the site thinking, transfer = the body.")
s.series("Status codes", [(f"max by (instance) (probe_http_status_code{{{SITE}}})", "{{instance}}")], 12, 12)
s.advance(8)

# ── Logs ─────────────────────────────────────────────────────────────────────
l = Board("tenant-logs", "Logs", "Every pod's logs, from Loki: how much, what is going wrong, and search.",
          [loki_var("namespace", "Namespace", "namespace"), loki_var("app", "App", "app", '{namespace=~"$namespace"}'), textbox("search", "Search")])
SEL = 'namespace=~"$namespace", app=~"$app"'
l.row("Now (over the selected time range)")
l.stat("Lines", f"sum(count_over_time({{{SEL}}} {RANGE}))", 0, loki=True)
l.stat("Errors", f'sum(count_over_time({{{SEL}, level="error"}} {RANGE}))', 4, steps=OK_BAD, loki=True)
l.stat("Warnings", f'sum(count_over_time({{{SEL}, level="warn"}} {RANGE}))', 8, steps=OK_WARN, loki=True)
l.stat("Panics", f'sum(count_over_time({{{SEL}}} |= "panicked at" {RANGE}))', 12, steps=OK_BAD, loki=True)
l.stat("Out of memory", f'sum(count_over_time({{{SEL}}} |~ "(?i)out of memory|OOMKilled" {RANGE}))', 16, steps=OK_BAD, loki=True)
l.stat("Bytes", f"sum(bytes_over_time({{{SEL}}} {RANGE}))", 20, unit="bytes", decimals=1, loki=True)
l.advance(4)
l.row("Volume")
l.series("Lines by namespace", [(f"sum by (namespace) (count_over_time({{{SEL}}} {STEP}))", "{{namespace}}")], 0, 8, loki=True, stack=True)
l.series("Lines by app", [(f"sum by (app) (count_over_time({{{SEL}}} {STEP}))", "{{app}}")], 8, 8, loki=True, stack=True)
l.series("Lines by level", [(f"sum by (level) (count_over_time({{{SEL}}} {STEP}))", "{{level}}")], 16, 8, loki=True, stack=True)
l.advance(8)
l.row("What is going wrong")
l.table("Errors and warnings by app", [
    ("Errors", f'sum by (namespace, app) (count_over_time({{{SEL}, level="error"}} {RANGE}))', "short"),
    ("Warnings", f'sum by (namespace, app) (count_over_time({{{SEL}, level="warn"}} {RANGE}))', "short"),
], 0, 10, 10, {"namespace": "Namespace", "app": "App"}, loki=True, sort="Errors")
l.logs("Errors and warnings", f'{{{SEL}, level=~"warn|error"}} |~ "(?i)$search" | line_format "{{{{.namespace}}}}/{{{{.app}}}}  {{{{__line__}}}}"', 10, 14, 10)
l.advance(10)
l.row("Everything")
l.logs("All lines", f'{{{SEL}}} |~ "(?i)$search" | line_format "{{{{.namespace}}}}/{{{{.app}}}}  {{{{__line__}}}}"', 0, 24, 14,
       description="A JSON line with a trace_id links to its trace.")
l.advance(14)

# ── Argo CD ──────────────────────────────────────────────────────────────────
g = Board("tenant-argocd", "Argo CD", "What is deployed from git and whether it matches: applications, syncs, and Argo's own work.", time="now-24h")
g.row("Now")
g.stat("Applications", "count(argocd_app_info)", 0)
g.stat("Out of sync", 'count(argocd_app_info{sync_status!="Synced"}) or vector(0)', 4, steps=OK_WARN)
g.stat("Not healthy", 'count(argocd_app_info{health_status!~"Healthy|"}) or vector(0)', 8, steps=OK_BAD)
g.stat("Syncs (24 h)", "sum(increase(argocd_app_sync_total[24h])) or vector(0)", 12)
g.stat("Failed syncs (24 h)", 'sum(increase(argocd_app_sync_total{phase=~"Error|Failed"}[24h])) or vector(0)', 16, steps=OK_BAD)
g.stat("Objects watched", "sum(argocd_cluster_api_resource_objects)", 20)
g.advance(4)
g.table("Applications", [("n", "max by (name, sync_status, health_status, repo, dest_namespace) (argocd_app_info)", "short")], 0, 24, 10,
        {"name": "Application", "sync_status": "Sync", "health_status": "Health", "repo": "Repository", "dest_namespace": "Namespace"}, hide=("n",))
g.advance(10)
g.row("Activity")
g.series("Syncs by application", [("sum by (name, phase) (increase(argocd_app_sync_total[$__rate_interval]))", "{{name}} {{phase}}")], 0, 12, stack=True)
g.series("Reconciles", [("sum by (dest_server) (rate(argocd_app_reconcile_count[$__rate_interval]))", "per second")], 12, 6, unit="ops")
g.series("Reconcile time (p95)", [("histogram_quantile(0.95, sum by (le) (rate(argocd_app_reconcile_bucket[$__rate_interval])))", "p95")], 18, 6, unit="s")
g.advance(8)
g.series("Git requests", [("sum by (request_type) (rate(argocd_git_request_total[$__rate_interval]))", "{{request_type}}")], 0, 8, unit="reqps", stack=True)
g.series("Kubernetes API calls", [("sum by (verb) (rate(argocd_app_k8s_request_total[$__rate_interval]))", "{{verb}}")], 8, 8, unit="reqps", stack=True)
g.series("Out of sync or not healthy", [
    ('count(argocd_app_info{sync_status!="Synced"}) or vector(0)', "out of sync"),
    ('count(argocd_app_info{health_status!~"Healthy|"}) or vector(0)', "not healthy")], 16, 8)
g.advance(8)
g.row("Logs")
g.logs("Argo CD warnings and errors", '{namespace="argocd"} |~ "level=(warning|error|fatal)"', 0, 24, 10)
g.advance(10)

# ── Logs and traces pipeline ─────────────────────────────────────────────────
t = Board("tenant-telemetry", "Logs and traces pipeline", "Whether logs and traces are arriving: Alloy reading pod logs, Loki storing them, Tempo taking spans, and the alert rules that read logs.")
t.row("Now")
t.stat("Loki", 'min(up{job="monitoring/loki"})', 0, w=3, steps=BAD_OK, mappings=UP_DOWN)
t.stat("Tempo", 'min(up{job="tempo"})', 3, w=3, steps=BAD_OK, mappings=UP_DOWN)
t.stat("Alloy", 'min(up{job="alloy"})', 6, w=3, steps=BAD_OK, mappings=UP_DOWN)
t.stat("Log lines stored (1 h)", "sum(increase(loki_distributor_lines_received_total[1h]))", 9, w=5)
t.stat("Log lines lost (1 h)", "(sum(increase(loki_write_dropped_entries_total[1h])) or vector(0)) + (sum(increase(loki_discarded_samples_total[1h])) or vector(0))", 14, w=5, steps=OK_BAD,
       description="Lines Alloy gave up sending plus lines Loki refused. Lines older than a day are skipped on purpose and not counted here.")
t.stat("Spans stored (1 h)", "sum(increase(tempo_distributor_spans_received_total[1h])) or vector(0)", 19, w=5)
t.advance(4)
t.row("Logs: Alloy to Loki")
t.series("Lines sent by Alloy", [("sum(rate(loki_write_sent_entries_total[$__rate_interval]))", "sent"),
                                 ("sum(rate(loki_write_dropped_entries_total[$__rate_interval]))", "dropped")], 0, 8, unit="cps")
t.series("Lines skipped by Alloy, by reason", [("sum by (reason) (rate(loki_process_dropped_lines_total[$__rate_interval]))", "{{reason}}")], 8, 8, unit="cps", stack=True,
         description="too_old = older than a day when first read (a pod's history on a restart of Alloy).")
t.series("Push retries and time", [("sum(rate(loki_write_batch_retries_total[$__rate_interval]))", "retries per second"),
                                   ("histogram_quantile(0.95, sum by (le) (rate(loki_write_request_duration_seconds_bucket[$__rate_interval])))", "p95 push seconds")], 16, 8)
t.advance(8)
t.series("Lines Loki took, and refused", [("sum(rate(loki_distributor_lines_received_total[$__rate_interval]))", "received"),
                                          ("sum by (reason) (rate(loki_discarded_samples_total[$__rate_interval]))", "refused: {{reason}}")], 0, 8, unit="cps")
t.series("Bytes Loki took", [("sum(rate(loki_distributor_bytes_received_total[$__rate_interval]))", "bytes")], 8, 8, unit="Bps")
t.series("Streams in memory", [("sum(loki_ingester_memory_streams)", "streams")], 16, 8)
t.advance(8)
t.series("Loki requests by route and status", [('sum by (route, status_code) (rate(loki_request_duration_seconds_count{route!~"/?(metrics|ready).*"}[$__rate_interval]))', "{{route}} {{status_code}}")], 0, 12, unit="reqps", stack=True)
t.series("Log alert rules", [("sum(loki_ruler_managers_total)", "rule groups loaded"),
                             ("sum(increase(loki_prometheus_rule_evaluation_failures_total[$__rate_interval])) or vector(0)", "failed evaluations")], 12, 12,
         description="Zero rule groups means alerts on logs aren't running.")
t.advance(8)
t.row("Traces: apps to Tempo")
t.series("Spans received", [("sum(rate(tempo_distributor_spans_received_total[$__rate_interval]))", "spans")], 0, 8, unit="cps")
t.series("Spans accepted and refused", [("sum by (transport) (rate(tempo_receiver_accepted_spans[$__rate_interval]))", "accepted {{transport}}"),
                                        ("sum by (transport) (rate(tempo_receiver_refused_spans[$__rate_interval]))", "refused {{transport}}")], 8, 8, unit="cps")
t.series("Traces in memory and blocks on disk", [("sum(tempo_live_store_live_traces)", "live traces"), ("sum(tempodb_blocklist_length)", "blocks")], 16, 8)
t.advance(8)
t.row("Their own logs")
t.logs("Warnings and errors from Loki, Tempo and Alloy", '{namespace="monitoring", app=~"loki|tempo|alloy"} |~ "(?i)level=(warn|error)|\\"level\\":\\"(warn|error)"', 0, 24, 10)
t.advance(10)

BOARDS = [(o, "overview"), (a, "app"), (s, "sites"), (l, "logs"), (g, "argocd"), (t, "telemetry")]

if __name__ == "__main__":
    print("# GENERATED by tools/dashboards.py: edit there and regenerate, not here.")
    print("# Tenant-wide dashboards (Grafana folder \"Tenant\"). The sidecar loads ConfigMaps labelled grafana_dashboard: \"1\".")
    docs = []
    for board, key in BOARDS:
        out = ["apiVersion: v1", "kind: ConfigMap", "metadata:", f"  name: tenant-dashboard-{key}", "  namespace: monitoring",
               "  labels:", '    grafana_dashboard: "1"', "  annotations:", "    grafana_folder: Tenant", "data:", f"  tenant-{key}.json: |-"]
        out += ["    " + line for line in json.dumps(board.json(), indent=1).splitlines()]
        docs.append("\n".join(out))
    print("\n---\n".join(docs))
