//! Speed baseline of the Rust proof of concept (odoo-dev-specs).
//!
//! Builds a deterministic dataset in `<data dir>` (kept, so the Python rewrite is
//! measured on the very same files), then times the backend operations a user
//! waits on. Prints one JSON object with the median of each measurement.
//!
//! ```text
//! cargo run --release -- ../data
//! ```

use std::collections::HashMap;
use std::fs;
use std::path::Path;
use std::time::Instant;

use anyhow::Result;
use excalidraw::Scene;
use serde_json::{json, Value};
use specs_core::providers::Provider;
use specs_core::transcript::TranscriptEntry;
use specs_core::workspace::Workspace;
use specs_mcp::browser::Element;
use specs_mcp::plan::{build, ShotData, SpecPlan};

const PROJECTS: usize = 30;
const SESSIONS_PER_PROJECT: usize = 20;
const ENTRIES_PER_SESSION: usize = 120;
const BIG_SESSION_ENTRIES: usize = 3000;
const SECTIONS: usize = 12;
fn screenshot_bytes() -> usize { std::env::var("SHOT_BYTES").ok().and_then(|v| v.parse().ok()).unwrap_or(300_000) }
const STREAM_LINES: usize = 10_000;
const CLAUDE_FIXTURE: &str =
    "../../../odoo-dev-specs/crates/specs-core/tests/fixtures/claude_read_tool.jsonl";

const WORDS: &[&str] = &[
    "quotation", "delivery", "deadline", "invoice", "warehouse", "customer", "field",
    "report", "approval", "manager", "stock", "picking", "partner", "price", "discount",
    "product", "tax", "journal", "payment", "project", "task", "timesheet", "studio",
    "automation", "button", "form", "list", "kanban", "the", "should", "when", "is", "a",
];

/// Small deterministic generator, so every run (Rust or Python) gets the same data.
struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_mul(6_364_136_223_846_793_005).wrapping_add(1);
        self.0 >> 33
    }
    fn sentence(&mut self, words: usize) -> String {
        (0..words)
            .map(|_| WORDS[self.next() as usize % WORDS.len()])
            .collect::<Vec<_>>()
            .join(" ")
    }
}

fn entries(rng: &mut Rng, n: usize) -> Vec<TranscriptEntry> {
    (0..n)
        .map(|i| match i % 4 {
            0 => TranscriptEntry::User { text: rng.sentence(25) },
            1 => TranscriptEntry::Tool { name: "odoo_views".into(), is_error: false },
            _ => TranscriptEntry::Assistant { text: rng.sentence(120) },
        })
        .collect()
}

/// A PNG of the given size, padded to a realistic screenshot weight.
fn png(width: u32, height: u32, rng: &mut Rng) -> Vec<u8> {
    let mut bytes = vec![0x89, b'P', b'N', b'G', 0x0D, 0x0A, 0x1A, 0x0A, 0, 0, 0, 13];
    bytes.extend(b"IHDR");
    bytes.extend(width.to_be_bytes());
    bytes.extend(height.to_be_bytes());
    bytes.extend([8, 6, 0, 0, 0]);
    while bytes.len() < screenshot_bytes() {
        bytes.push(rng.next() as u8);
    }
    bytes
}

fn el(kind: &str, name: &str, text: &str, x: f64, y: f64, w: f64, h: f64) -> Element {
    serde_json::from_value(json!({"kind": kind, "name": name, "text": text,
        "x": x, "y": y, "w": w, "h": h}))
    .unwrap()
}

fn shot(name: &str, rng: &mut Rng) -> ShotData {
    ShotData {
        path: format!("screenshots/{name}.png"),
        png: png(1440, 900, rng),
        problems: Vec::new(),
        map: vec![
            el("label", "validity_date", "Expiration", 100.0, 300.0, 120.0, 24.0),
            el("field", "validity_date", "12/31/2026", 300.0, 300.0, 200.0, 24.0),
            el("button", "action_confirm", "Confirm", 40.0, 120.0, 90.0, 30.0),
            el("label", "x_deadline", "Deadline", 100.0, 340.0, 140.0, 24.0),
            el("field", "x_deadline", "12/20/2026", 300.0, 340.0, 200.0, 24.0),
        ],
    }
}

/// A large spec: SECTIONS requirements of two screens each, notes and links.
fn big_plan() -> Value {
    let sections: Vec<Value> = (0..SECTIONS)
        .map(|i| {
            json!({
                "title": format!("Requirement {i}: quotation deadline"),
                "text": ["1. The salesperson fills the quotation", "2. Confirms it"],
                "screens": [
                    {"name": format!("today{i}"), "page": "/odoo/sales/3", "model": "sale.order",
                     "caption": "CURRENT",
                     "notes": [{"lines": ["Confirm is allowed", "without a date"],
                                "anchor": "button:action_confirm"}]},
                    {"name": format!("expected{i}"), "page": "/odoo/sales/3", "model": "sale.order",
                     "new_fields": [{"near": "validity_date", "label": "Deadline",
                                     "value": "12/20/2026", "technical": "x_deadline", "type": "date"}],
                     "notes": [{"lines": ["Blocked if the", "deadline is empty"],
                                "anchor": "button:action_confirm"},
                               {"lines": ["Copied to the delivery"]}]}
                ]
            })
        })
        .collect();
    let links: Vec<Value> = (0..SECTIONS)
        .map(|i| json!({"from": format!("today{i}"), "to": format!("expected{i}"), "label": "becomes"}))
        .collect();
    json!({
        "title": "Large benchmark spec",
        "need": "Sales want to promise a delivery date on each quotation.",
        "context": ["Customers ask for a date before they sign."],
        "version": "19.0",
        "modules": ["sale_management"],
        "sections": sections,
        "links": links,
        "tests": ["Salesperson: confirms without a deadline -> blocked"]
    })
}

const EMPTY: &str = r##"{"type":"excalidraw","version":2,"source":"x","elements":[],"appState":{"viewBackgroundColor":"#ffffff"},"files":{}}"##;

fn median_ms(runs: usize, mut f: impl FnMut()) -> f64 {
    f(); // warm the file cache
    let mut times: Vec<f64> = (0..runs)
        .map(|_| {
            let t = Instant::now();
            f();
            t.elapsed().as_secs_f64() * 1000.0
        })
        .collect();
    times.sort_by(f64::total_cmp);
    (times[runs / 2] * 1000.0).round() / 1000.0
}

fn main() -> Result<()> {
    let data = std::env::args().nth(1).unwrap_or_else(|| "../data".into());
    let data = Path::new(&data);
    if data.exists() {
        fs::remove_dir_all(data)?;
    }
    let root = data.join("workspace");
    let ws = Workspace::new(&root);
    let mut rng = Rng(42);

    // Dataset ------------------------------------------------------------------
    let t = Instant::now();
    let mut big_session = String::new();
    for p in 0..PROJECTS {
        let project = format!("Client {p:02}");
        ws.create_project(&project)?;
        for s in 0..SESSIONS_PER_PROJECT {
            let meta = ws.create_session(&project, &rng.sentence(4), Provider::Claude)?;
            let n = if p == 0 && s == 0 { BIG_SESSION_ENTRIES } else { ENTRIES_PER_SESSION };
            ws.append_transcript(&meta.id, &entries(&mut rng, n))?;
            if p == 0 && s == 0 {
                big_session = meta.id;
            }
        }
    }
    let plan_json = big_plan();
    fs::write(data.join("plan.json"), serde_json::to_string_pretty(&plan_json)?)?;
    let plan: SpecPlan = serde_json::from_value(plan_json)?;
    let shots: HashMap<String, ShotData> = (0..SECTIONS)
        .flat_map(|i| [format!("today{i}"), format!("expected{i}")])
        .map(|n| {
            let s = shot(&n, &mut rng);
            (n, s)
        })
        .collect();
    let mut scene = Scene::parse(EMPTY)?;
    build(&mut scene, &plan, &shots)?;
    let scene_json = scene.to_json();
    ws.write_scene(&big_session, &scene_json)?;
    let fixture = fs::read_to_string(CLAUDE_FIXTURE)?;
    let fixture_lines: Vec<&str> = fixture.lines().filter(|l| !l.trim().is_empty()).collect();
    let stream: Vec<&str> = fixture_lines.iter().cycle().take(STREAM_LINES).copied().collect();
    fs::write(data.join("claude_stream.jsonl"), stream.join("\n"))?;
    fs::write(data.join("big_session_id.txt"), &big_session)?;
    let dataset_s = t.elapsed().as_secs_f64();

    // Measurements -------------------------------------------------------------
    let results = json!({
        "dataset": {
            "sessions": PROJECTS * SESSIONS_PER_PROJECT,
            "big_transcript_entries": BIG_SESSION_ENTRIES,
            "scene_mb": (scene_json.len() as f64 / 1e6 * 10.0).round() / 10.0,
            "plan_screens": SECTIONS * 2,
            "stream_lines": STREAM_LINES,
            "build_seconds": (dataset_s * 10.0).round() / 10.0,
        },
        "median_ms": {
            "list_projects": median_ms(20, || { ws.list().unwrap(); }),
            "read_big_transcript": median_ms(20, || { ws.read_transcript(&big_session).unwrap(); }),
            "search_all_sessions": median_ms(10, || {
                specs_core::search::search(&ws, "delivery deadline", 50).unwrap();
            }),
            "load_scene": median_ms(20, || { Scene::parse(&ws.read_scene(&big_session).unwrap()).unwrap(); }),
            "save_scene": median_ms(20, || { ws.write_scene(&big_session, &scene_json).unwrap(); }),
            "spec_build_layout": median_ms(20, || {
                let mut s = Scene::parse(EMPTY).unwrap();
                build(&mut s, &plan, &shots).unwrap();
            }),
            "parse_claude_stream": median_ms(20, || {
                for line in &stream {
                    specs_core::claude::parse_line(line);
                }
            }),
        }
    });
    println!("{}", serde_json::to_string_pretty(&results)?);
    Ok(())
}
