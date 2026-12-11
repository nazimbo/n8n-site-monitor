"""Build the two n8n workflow files.

python3 build.py              -> workflows/*.json with the ntfy topic placeholder (safe to publish)
python3 build.py TOPIC OUTDIR -> same files with the real topic, for import on the server
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
TOPIC = sys.argv[1] if len(sys.argv) > 1 else "YOUR_NTFY_TOPIC"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "workflows"
NTFY = f"https://ntfy.sh/{TOPIC}"
SITES = json.loads((HERE / "sites.json").read_text())

MAIN_ID = "SiteMonitorDaily"
ERROR_ID = "SiteMonitorOnError"

REPORT_JS = r"""
// Build one report from every checked site.
const results = $input.all().map(i => i.json);
const down = results.filter(r => !r.ok);
const total = results.length;

const line = r => `- **${r.name}**: ${r.status ? 'HTTP ' + r.status : (r.error || 'no answer')} (${r.url})`;
const parts = [];
if (down.length === 0) parts.push(`All ${total} sites answer.`);
else parts.push(`${down.length} of ${total} sites are down:`, ...down.map(line));

return [{
  json: {
    checkedAt: $now.setZone('Europe/Paris').toFormat('dd/MM/yyyy HH:mm'),
    total,
    up: total - down.length,
    down: down.map(r => ({ name: r.name, url: r.url, status: r.status, error: r.error })),
    title: down.length ? `${down.length} site(s) down` : `${total}/${total} sites up`,
    priority: down.length ? '4' : '2',
    tags: down.length ? 'rotating_light' : 'white_check_mark',
    message: parts.join('\n'),
  },
}];
"""


def node(name, type_, version, pos, params, **extra):
    n = {"parameters": params, "name": name, "type": type_, "typeVersion": version,
         "position": pos, "id": name.lower().replace(" ", "-").replace("?", "")}
    n.update(extra)
    return n


def assign(name, value, type_="string"):
    return {"id": name, "name": name, "value": value, "type": type_}


def ntfy_node(name, pos, title, priority, tags, body):
    return node(name, "n8n-nodes-base.httpRequest", 4.2, pos, {
        "method": "POST",
        "url": NTFY,
        "sendHeaders": True,
        "headerParameters": {"parameters": [
            {"name": "Title", "value": title},
            {"name": "Priority", "value": priority},
            {"name": "Tags", "value": tags},
            {"name": "Markdown", "value": "yes"},
        ]},
        "sendBody": True,
        "contentType": "raw",
        "rawContentType": "text/markdown",
        "body": body,
        "options": {},
    }, retryOnFail=True, maxTries=3, waitBetweenTries=5000)


main_nodes = [
    node("Every morning at 8", "n8n-nodes-base.scheduleTrigger", 1.2, [0, 0], {
        "rule": {"interval": [{"field": "cronExpression", "expression": "0 8 * * *"}]}}),
    node("On demand (webhook)", "n8n-nodes-base.webhook", 2, [0, 220], {
        "path": "site-report", "httpMethod": "GET", "responseMode": "responseNode", "options": {}},
        webhookId="b1d6f0a2-5c3e-4f7a-9a51-2f0c6e8d4a10"),
    node("Sites to watch", "n8n-nodes-base.set", 3.4, [240, 110], {
        "mode": "raw", "jsonOutput": json.dumps({"sites": SITES}, ensure_ascii=False, indent=1),
        "options": {}}),
    node("One item per site", "n8n-nodes-base.splitOut", 1, [460, 110], {
        "fieldToSplitOut": "sites", "options": {}}),
    node("Check site", "n8n-nodes-base.httpRequest", 4.2, [680, 110], {
        "url": "={{ $json.url }}",
        "sendHeaders": True,
        "headerParameters": {"parameters": [{"name": "User-Agent", "value": "n8n-site-monitor/1"}]},
        "options": {
            "batching": {"batch": {"batchSize": 4, "batchInterval": 250}},
            "redirect": {"redirect": {"followRedirects": True, "maxRedirects": 5}},
            "response": {"response": {"fullResponse": True, "neverError": True, "responseFormat": "text"}},
            "timeout": 15000,
        }}, onError="continueRegularOutput", retryOnFail=True, maxTries=2, waitBetweenTries=3000),
    node("Keep the result", "n8n-nodes-base.set", 3.4, [900, 110], {
        "assignments": {"assignments": [
            assign("name", "={{ $('One item per site').item.json.name }}"),
            assign("url", "={{ $('One item per site').item.json.url }}"),
            assign("status", "={{ $json.statusCode ?? 0 }}", "number"),
            assign("ok", "={{ ($json.statusCode ?? 0) >= 200 && ($json.statusCode ?? 0) < 400 }}", "boolean"),
            assign("error", "={{ $json.error?.message ?? '' }}"),
        ]}, "options": {}}),
    node("Build the report", "n8n-nodes-base.code", 2, [1120, 110], {
        "mode": "runOnceForAllItems", "language": "javaScript", "jsCode": REPORT_JS.strip()}),
    node("Called by webhook?", "n8n-nodes-base.if", 2.2, [1340, 110], {
        "conditions": {
            "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
            "conditions": [{"id": "from-webhook",
                            "leftValue": "={{ $('On demand (webhook)').isExecuted }}",
                            "rightValue": "", "operator": {"type": "boolean", "operation": "true",
                                                           "singleValue": True}}],
            "combinator": "and"},
        "options": {}}),
    node("Answer with JSON", "n8n-nodes-base.respondToWebhook", 1.1, [1580, 0], {
        "respondWith": "json", "responseBody": "={{ $json }}", "options": {}}),
    ntfy_node("Push to phone (ntfy)", [1580, 220], "={{ $json.title }}", "={{ $json.priority }}",
              "={{ $json.tags }}", "={{ $json.message }}"),
]


def links(*pairs):
    c = {}
    for src, dst, out in pairs:
        c.setdefault(src, {"main": []})
        while len(c[src]["main"]) <= out:
            c[src]["main"].append([])
        c[src]["main"][out].append({"node": dst, "type": "main", "index": 0})
    return c


main = {
    "id": MAIN_ID,
    "name": "Daily site report",
    "nodes": main_nodes,
    "connections": links(
        ("Every morning at 8", "Sites to watch", 0),
        ("On demand (webhook)", "Sites to watch", 0),
        ("Sites to watch", "One item per site", 0),
        ("One item per site", "Check site", 0),
        ("Check site", "Keep the result", 0),
        ("Keep the result", "Build the report", 0),
        ("Build the report", "Called by webhook?", 0),
        ("Called by webhook?", "Answer with JSON", 0),
        ("Called by webhook?", "Push to phone (ntfy)", 1),
    ),
    "settings": {"executionOrder": "v1", "timezone": "Europe/Paris", "errorWorkflow": ERROR_ID,
                 "saveManualExecutions": True},
    "active": False,
    "pinData": {},
}

error = {
    "id": ERROR_ID,
    "name": "Alert when the site report fails",
    "nodes": [
        node("When a workflow fails", "n8n-nodes-base.errorTrigger", 1, [0, 0], {}),
        ntfy_node("Alert on phone (ntfy)", [240, 0], "n8n: a workflow failed", "4", "warning",
                  "=**{{ $json.workflow.name }}** failed at node *{{ $json.execution.lastNodeExecuted }}*:\n"
                  "{{ $json.execution.error.message }}\n\n{{ $json.execution.url }}"),
    ],
    "connections": links(("When a workflow fails", "Alert on phone (ntfy)", 0)),
    "settings": {"executionOrder": "v1"},
    "active": False,
    "pinData": {},
}

OUT.mkdir(parents=True, exist_ok=True)
for wf, fname in ((main, "daily-site-report.json"), (error, "alert-on-failure.json")):
    (OUT / fname).write_text(json.dumps(wf, ensure_ascii=False, indent=2) + "\n")
print("written to", OUT)
