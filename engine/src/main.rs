#![cfg_attr(windows, windows_subsystem = "windows")]
use anyhow::{bail, ensure, Context, Result};
use chrono::{Datelike, Duration as Days, Local, NaiveDateTime, Timelike};
use rusqlite::{params, Connection, OptionalExtension};
use serde_json::{json, Value as V};
use std::{
    env, fs,
    io::{BufRead, BufReader, Write},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::mpsc,
    thread,
    time::{Duration, Instant},
};
mod batch;
mod commands;
mod scheduler;

fn now() -> i64 {
    Local::now().timestamp()
}
fn stamp() -> String {
    Local::now().format("%F %T").to_string()
}
fn s(v: &V) -> &str {
    v.as_str().unwrap_or("")
}
fn n(v: &V) -> i64 {
    v.as_i64().or_else(|| s(v).parse().ok()).unwrap_or_default()
}
fn list(v: &V) -> Vec<V> {
    v.as_array().cloned().unwrap_or_default()
}
fn merge(a: &mut V, b: &V) {
    if let (Some(a), Some(b)) = (a.as_object_mut(), b.as_object()) {
        a.extend(b.clone())
    }
}
fn atomic(path: &Path, bytes: &[u8]) -> Result<()> {
    let tmp = path.with_extension("new");
    fs::write(&tmp, bytes)?;
    for _ in 0..5 {
        if fs::rename(&tmp, path).is_ok() {
            return Ok(());
        }
        thread::sleep(Duration::from_millis(20));
    }
    fs::rename(tmp, path)?;
    Ok(())
}
fn read(path: &Path) -> Result<V> {
    let t = fs::read_to_string(path)?;
    Ok(serde_json::from_str(t.trim_start_matches('\u{feff}'))?)
}
fn rows(db: &Connection, sql: &str) -> Result<V> {
    let mut stmt = db.prepare(sql)?;
    let len = stmt.column_count();
    let result = stmt
        .query_map([], |r| {
            let mut row = vec![];
            for i in 0..len {
                row.push(match r.get_ref(i)? {
                    rusqlite::types::ValueRef::Integer(k) => json!(k),
                    rusqlite::types::ValueRef::Text(t) => json!(String::from_utf8_lossy(t)),
                    _ => V::Null,
                })
            }
            Ok(V::Array(row))
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(V::Array(result))
}
struct Worker {
    child: Child,
    rx: mpsc::Receiver<V>,
}
impl Worker {
    fn launch() -> Result<Self> {
        let mut cmd = Command::new(env::current_exe()?.with_file_name("Media.exe"));
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x08000000);
        }
        if !cfg!(windows) {
            cmd = Command::new("python");
            cmd.arg("media_service.py");
        }
        let mut child = cmd
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()?;
        let out = child.stdout.take().context("Missing worker pipe")?;
        let (tx, rx) = mpsc::channel();
        thread::spawn(move || {
            for line in BufReader::new(out).lines().map_while(Result::ok) {
                if let Ok(v) = serde_json::from_str(&line) {
                    if tx.send(v).is_err() {
                        break;
                    }
                }
            }
        });
        Ok(Self { child, rx })
    }
    fn send(&mut self, msg: V) -> Result<()> {
        writeln!(
            self.child.stdin.as_mut().context("Worker unavailable")?,
            "{}",
            msg
        )?;
        Ok(())
    }
}
impl Drop for Worker {
    fn drop(&mut self) {
        self.child.stdin.take();
        for _ in 0..25 {
            if matches!(self.child.try_wait(), Ok(Some(_))) {
                return;
            }
            thread::sleep(Duration::from_millis(40));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}
struct Engine {
    root: PathBuf,
    db: Connection,
    hist: Connection,
    state: V,
    cfg: V,
    undo: Vec<(usize, V)>,
    worker: Option<Worker>,
    tasks: Vec<String>,
    batch: Option<batch::Batch>,
    exit: bool,
    smoke: bool,
    condition: String,
    override_until: i64,
    cache: String,
    last_tick: i64,
    last_task: i64,
    maintenance: i64,
    watch: i64,
    metrics: i64,
    previews: Vec<String>,
    dirty: bool,
}
const PREFS:&str="queue edits playlists pins removed options identities accounts youtube tiktok links metrics refreshed audience versions jobTimes watched lastReleaseCheck";
impl Engine {
    fn open(root: PathBuf, smoke: bool) -> Result<Self> {
        let dir = root.parent().context("Missing parent")?;
        let db = Connection::open(dir.join("calendar.db"))?;
        db.execute_batch(include_str!("calendar.sql"))?;
        let hist = Connection::open(dir.join("history.db"))?;
        hist.execute_batch(include_str!("history.sql"))?;
        if hist
            .prepare("SELECT fingerprint FROM posted_videos")
            .is_err()
        {
            hist.execute_batch("ALTER TABLE posted_videos ADD COLUMN fingerprint TEXT DEFAULT ''")?;
        }
        if hist.prepare("SELECT platform FROM posted_videos").is_err() {
            hist.execute_batch("ALTER TABLE posted_videos ADD COLUMN platform TEXT DEFAULT ''")?;
        }
        let mut cfg: V = serde_json::from_str(include_str!("config.json"))?;
        let mut state: V = serde_json::from_str(include_str!("state.json"))?;
        let file = dir.join("config.json");
        if file.exists() {
            let old = read(&file)?;
            ensure!(old.is_object(), "Invalid config");
            if !dir.join("config.before-060.json").exists() {
                fs::copy(&file, dir.join("config.before-060.json"))?;
            }
            merge(&mut cfg, &old)
        }
        for key in PREFS.split_whitespace() {
            if let Some(raw) = db
                .query_row("SELECT value FROM prefs WHERE key=?", [key], |r| {
                    r.get::<_, String>(0)
                })
                .optional()?
            {
                let v: V = serde_json::from_str(&raw)?;
                if state[key].is_object() {
                    merge(&mut state[key], &v)
                } else if v.is_array() == state[key].is_array() {
                    state[key] = v;
                }
            }
        }
        let marker = dir.join("first-mode.txt");
        if let Ok(m) = fs::read_to_string(&marker) {
            state["options"]["advanced"] = json!(m.trim() == "1");
        }
        let recovery = dir.join("recovery.json");
        if let Ok(v) = read(&recovery) {
            if v["active"] == true {
                for src in list(&v["queue"])
                    .into_iter()
                    .skip(n(&v["current_index"]) as usize)
                {
                    if !list(&state["queue"]).contains(&src) {
                        state["queue"].as_array_mut().unwrap().push(src)
                    }
                }
                state["notice"] =
                    json!("Interrupted queue recovered. Verify destinations before restarting.");
            }
        }
        ensure!(
            cfg["channels"].is_array() && cfg["pending"].is_array() && cfg["dismissed"].is_array(),
            "Invalid saved channel settings"
        );
        let mut e = Self {
            root,
            db,
            hist,
            state,
            cfg,
            undo: vec![],
            worker: None,
            tasks: vec![],
            batch: None,
            exit: false,
            smoke,
            condition: String::new(),
            override_until: 0,
            cache: String::new(),
            last_tick: 0,
            last_task: 0,
            maintenance: now() + 25,
            watch: 0,
            metrics: now() + 60,
            previews: vec![],
            dirty: true,
        };
        e.save()?;
        let _ = fs::remove_file(marker);
        if !s(&e.state["notice"]).is_empty() {
            let _ = fs::remove_file(recovery);
        }
        e.refresh()?;
        if !smoke && cfg!(windows) {
            e.task("registry", V::Null)?;
        }
        Ok(e)
    }
    fn dir(&self) -> &Path {
        self.root.parent().unwrap()
    }
    fn save(&mut self) -> Result<()> {
        let tx = self.db.transaction()?;
        for k in PREFS.split_whitespace() {
            tx.execute("INSERT INTO prefs VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value WHERE value!=excluded.value",params![k,self.state[k].to_string()])?;
        }
        tx.commit()?;
        atomic(
            &self.dir().join("config.json"),
            &serde_json::to_vec(&self.cfg)?,
        )?;
        self.dirty = true;
        Ok(())
    }
    fn refresh(&mut self) -> Result<()> {
        let st = &mut self.state;
        for k in ["profile", "browser", "visibility", "pending"] {
            st[k] = self.cfg[k].clone();
        }
        st["video"] = self.cfg.clone();
        st["first"] = json!(self.cfg["setup_complete"] != true);
        for (key, field) in [
            ("notify", "notifications"),
            ("update", "auto_update"),
            ("tray", "background"),
        ] {
            st[key] = self.cfg[field].clone()
        }
        st["target"] = json!(commands::target(st));
        st["undo"] = json!(!self.undo.is_empty());
        st["busy"] = json!(self.batch.is_some());
        st["history"]=rows(&self.hist,"SELECT url,title,date,account,status,file_path,platform FROM posted_videos ORDER BY date DESC LIMIT 200")?;
        st["holds"] = rows(
            &self.hist,
            "SELECT source,target,slot,part FROM post_attempts WHERE state='Review' ORDER BY stamp",
        )?;
        st["events"] = rows(
            &self.db,
            "SELECT stamp,status,detail FROM events ORDER BY id DESC LIMIT 100",
        )?;
        st["jobs"]=rows(&self.db,"SELECT id,source,target,due,state,options FROM jobs WHERE state!='Cancelled' ORDER BY due")?.as_array().unwrap().iter().map(|r|{
 let opts:V=serde_json::from_str(s(&r[5])).unwrap_or_default();
 json!({"id":r[0],"source":r[1],"target":r[2],"due":r[3],"state":r[4],"profile":opts["profile"]})
 }).collect();
        st["posted"] = json!(self.hist.query_row(
            "SELECT count(*) FROM posted_videos WHERE status='Posted'",
            [],
            |r| r.get::<_, i64>(0)
        )?);
        st["failed"] = json!(self.db.query_row(
            "SELECT count(*) FROM events WHERE status='Failed'",
            [],
            |r| r.get::<_, i64>(0)
        )?);
        let times = list(&st["jobTimes"]);
        st["average"] = json!(times.iter().map(n).sum::<i64>() / times.len().max(1) as i64);
        st["week"] = json!({});
        for i in 0..7 {
            let day = (Local::now().date_naive() - Days::days(i)).to_string();
            st["week"][&day] = json!(self.hist.query_row(
                "SELECT count(*) FROM posted_videos WHERE status='Posted' AND date LIKE ?",
                [format!("{day}%")],
                |r| r.get::<_, i64>(0)
            )?);
        }
        let mut feeds = vec![];
        for f in list(&self.cfg["channels"]) {
            let details = self
                .db
                .query_row(
                    "SELECT value FROM prefs WHERE key=?",
                    [format!("profile:{}", s(&f["url"]))],
                    |r| r.get::<_, String>(0),
                )
                .optional()?
                .and_then(|t| serde_json::from_str::<V>(&t).ok())
                .unwrap_or(json!({}));
            let due =
                chrono::DateTime::from_timestamp(f["due"].as_f64().unwrap_or_default() as i64, 0)
                    .unwrap_or_default()
                    .with_timezone(&Local)
                    .format("%F %R")
                    .to_string();
            feeds.push(json!({"details":details,"rule":f,"url":f["url"],"enabled":f["enabled"],"target":f["platform"],"mode":f["mode"],"due":due}));
        }
        st["feeds"] = json!(feeds);
        st["free"] = json!((fs2::available_space(&self.root)? as f64 / 10737418.24).round() / 100.);
        st["forecast"] = json!(
            (list(&st["queue"])
                .iter()
                .filter_map(|v| fs::metadata(s(v)).ok())
                .map(|m| m.len() as f64)
                .sum::<f64>()
                / 5368709.12)
                .round()
                / 100.
        );
        self.dirty = false;
        Ok(())
    }
    fn snapshot(&mut self) -> Result<()> {
        if self.dirty {
            self.refresh()?
        }
        let text = self.state.to_string();
        if text != self.cache {
            atomic(&self.root.join("state.json"), text.as_bytes())?;
            self.cache = text;
        }
        Ok(())
    }
    fn send(&mut self, v: V) -> Result<()> {
        if self.worker.is_none() {
            self.worker = Some(Worker::launch()?)
        }
        self.worker.as_mut().unwrap().send(v)
    }
    fn task(&mut self, key: &str, data: V) -> Result<()> {
        if !self.tasks.iter().any(|k| k == key) {
            self.send(json!({"op":key,"data":data}))?;
            self.last_task = now();
            self.tasks.push(key.into());
        }
        Ok(())
    }
    fn tick(&mut self) -> Result<()> {
        let mut changed = false;
        let mut files = fs::read_dir(&self.root)?
            .flatten()
            .map(|f| f.path())
            .filter(|p| p.extension().is_some_and(|x| x == "cmdjson"))
            .collect::<Vec<_>>();
        files.sort();
        for f in files {
            changed = true;
            let req = read(&f);
            fs::remove_file(f)?;
            if let Err(err) = req.and_then(|q| self.command(q)) {
                self.state["noticeId"] = json!(n(&self.state["noticeId"]) + 1);
                self.state["notice"] = json!(err.to_string());
            }
            if self.exit {
                return Ok(());
            }
        }
        while let Some(msg) = self.worker.as_ref().and_then(|w| w.rx.try_recv().ok()) {
            changed = true;
            let batch_op = matches!(s(&msg["op"]), "item" | "begin" | "end");
            if let Err(e) = self.reply(msg) {
                self.state["notice"] = json!(e.to_string());
                if batch_op && self.batch.is_some() {
                    self.finish(false)?;
                }
            }
        }
        if let Some(w) = &mut self.worker {
            if let Some(code) = w.child.try_wait()? {
                changed = true;
                self.worker = None;
                self.tasks.clear();
                self.state["login"] = V::Null;
                self.state["checking"] = json!(false);
                self.state["notice"] =
                    json!("Media helper stopped. Review History before retrying.");
                atomic(
                    &self.root.join("worker-exit.json"),
                    json!({"utc":stamp(),"code":code.code()})
                        .to_string()
                        .as_bytes(),
                )?;
                if self.batch.is_some() {
                    self.finish(false)?;
                }
            }
        }
        if !changed && !self.dirty && self.batch.is_none() && self.last_tick == now() {
            return Ok(());
        }
        self.last_tick = now();
        let old_wait = n(&self.state["checkWait"]);
        let old_hold = self.state["hold"].clone();
        self.periodic()?;
        if self.worker.is_some()
            && self.tasks.is_empty()
            && self.batch.is_none()
            && now() - self.last_task >= 20
        {
            self.worker = None;
        }
        if changed
            || self.dirty
            || self.batch.is_some()
            || self.state["hold"] != old_hold
            || old_wait != n(&self.state["checkWait"])
            || self.cache.is_empty()
        {
            self.snapshot()?
        }
        Ok(())
    }
}
#[cfg(windows)]
fn marker() {
    #[link(name = "kernel32")]
    extern "system" {
        fn CreateMutexW(a: usize, b: i32, c: *const u16) -> usize;
    }
    let name: Vec<u16> = "Local\\x3studios.AutoPostEngine.Worker\0"
        .encode_utf16()
        .collect();
    unsafe {
        CreateMutexW(0, 0, name.as_ptr());
    }
}
fn run() -> Result<()> {
    let args: Vec<String> = env::args().collect();
    ensure!(
        args.get(1).map(String::as_str) == Some("--bridge"),
        "Expected --bridge"
    );
    let root = PathBuf::from(args.get(2).context("No workspace")?);
    ensure!(root.is_absolute() && root.is_dir(), "Missing workspace");
    let lock = fs::OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(false)
        .open(root.join("worker.lock"))?;
    fs2::FileExt::try_lock_exclusive(&lock)?;
    #[cfg(windows)]
    marker();
    atomic(
        &root.join("engine.pid"),
        std::process::id().to_string().as_bytes(),
    )?;
    let mut e = Engine::open(root.clone(), args.iter().any(|a| a == "--smoke-test"))?;
    let start = Instant::now();
    while !e.exit {
        if let Err(error) = e.tick() {
            e.state["notice"] = json!(format!("Engine error: {error}"));
            let _ = e.snapshot();
        }
        if start.elapsed().as_secs() > 90
            && e.batch.is_none()
            && e.cfg["background"] != true
            && fs::metadata(root.join("alive"))
                .and_then(|m| m.modified())
                .ok()
                .and_then(|t| t.elapsed().ok())
                .is_none_or(|a| a.as_secs() > 90)
        {
            break;
        }
        thread::sleep(Duration::from_millis(if e.batch.is_some() || e.smoke {
            100
        } else {
            250
        }));
    }
    drop(e);
    let _ = fs::remove_file(root.join("engine.pid"));
    Ok(())
}
fn main() {
    if let Err(e) = run() {
        eprintln!("{e}");
        std::process::exit(1)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    pub(super) fn isolated(run: impl FnOnce(&mut Engine) -> Result<()>) -> Result<()> {
        let folder = env::temp_dir().join(format!(
            "ape-{}-{}",
            std::process::id(),
            thread::current().name().unwrap().replace(':', "-")
        ));
        let root = folder.join(".studio");
        fs::create_dir_all(&root)?;
        let mut e = Engine::open(root, true)?;
        let result = run(&mut e);
        drop(e);
        fs::remove_dir_all(folder)?;
        result
    }
    #[test]
    fn overnight() {
        let options = json!({"quiet":true,"quietStart":22,"quietEnd":7});
        for h in 0..24 {
            assert_eq!(scheduler::quiet(&options, h), !(7..22).contains(&h));
        }
    }
    #[test]
    fn queue_and_duplicates() -> Result<()> {
        isolated(|e| {
            e.command(json!({"action":"add","value":"https://youtu.be/abcd https://www.youtube.com/watch?v=abcd https://youtu.be/efgh"}))?;
            assert_eq!(list(&e.state["queue"]).len(), 2);
            e.command(json!({"action":"pin","value":"https://youtu.be/efgh"}))?;
            assert_eq!(e.state["queue"][0], "https://youtu.be/efgh");
            assert!(e.command(json!({"action":"order","sources":[]})).is_err());
            e.command(json!({"action":"delete","sources":["https://youtu.be/efgh"]}))?;
            e.command(json!({"action":"undo"}))?;
            assert_eq!(list(&e.state["queue"]).len(), 2);
            Ok(())
        })
    }
    #[test]
    fn slots() -> Result<()> {
        isolated(|e| {
            e.state["accounts"] = json!({"youtube · default · auto":"ok","tiktok · 2 · auto":"ok"});
            assert_eq!(commands::target(&e.state), "youtube");
            assert!(e
                .command(json!({"action":"run","profile":"default","value":"both"}))
                .is_err());
            e.state["accounts"]["tiktok · default · auto"] = json!("ok");
            assert_eq!(commands::target(&e.state), "both");
            Ok(())
        })
    }
    #[test]
    fn calendar() -> Result<()> {
        isolated(|e| {
            let q = json!({"action":"schedule","value":"https://youtu.be/abcd","target":"youtube","profile":"default","preset":"custom","when":"2099-01-01T10:00"});
            e.command(q.clone())?;
            assert!(e.command(q).is_err());
            e.command(json!({"action":"move","value":"1","day":"2099-01-02"}))?;
            e.refresh()?;
            assert_eq!(e.state["jobs"][0]["due"], "2099-01-02 10:00:00");
            e.command(json!({"action":"cancel","value":"1"}))?;
            e.refresh()?;
            assert!(list(&e.state["jobs"]).is_empty());
            Ok(())
        })
    }
    #[test]
    fn cooldown() -> Result<()> {
        isolated(|e| {
            e.state["lastReleaseCheck"] = json!(now());
            assert!(e.wait() >= 59);
            assert!(e.command(json!({"action":"check"})).is_err());
            Ok(())
        })
    }
    #[test]
    fn manual_recovery() -> Result<()> {
        isolated(|e| {
            fs::write(
                e.dir().join("recovery.json"),
                r#"{"active":true,"current_index":1,"queue":["done","pending"]}"#,
            )?;
            let recovered = Engine::open(e.root.clone(), true)?;
            assert_eq!(recovered.state["queue"], json!(["pending"]));
            Ok(())
        })
    }
}
