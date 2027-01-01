use super::*;
pub struct Batch {
    queue: Vec<V>,
    cfg: V,
    origin: Option<V>,
    index: usize,
    failed: usize,
    started: Instant,
    next: i64,
    stop: bool,
    guard: bool,
}
impl Engine {
    pub fn start(&mut self, queue: Vec<V>, mut cfg: V, origin: Option<V>) -> Result<()> {
        ensure!(!queue.is_empty(), "Add a video first.");
        ensure!(
            matches!(s(&cfg["platform"]), "youtube" | "tiktok" | "both" | "none"),
            "Invalid destination."
        );
        ensure!(self.batch.is_none(), "Batch already running.");
        merge(&mut cfg, &self.state["options"]);
        cfg["browser"] = self.cfg["browser"].clone();
        cfg["space"] = self.cfg["space"].clone();
        cfg["scheduled"] = json!(origin.is_some());
        cfg["queue"] = json!(queue);
        if origin.is_none() {
            cfg["edits"] = self.state["edits"].clone()
        }
        self.task("begin", cfg.clone())?;
        self.batch = Some(Batch {
            queue,
            cfg,
            origin,
            index: 0,
            failed: 0,
            started: Instant::now(),
            next: 0,
            stop: false,
            guard: false,
        });
        self.state["paused"] = json!(false);
        self.state["percent"] = json!("0%");
        self.state["status"] = json!("Preparing batch…");
        self.dirty = true;
        Ok(())
    }
    pub fn control(&mut self, a: &str, q: &V) -> Result<()> {
        if a == "cancelLogin" {
            if !self.state["login"].is_null() {
                self.send(json!({"op":"cancelLogin"}))?
            }
            return Ok(());
        }
        let Some(b) = self.batch.as_mut() else {
            return Ok(());
        };
        if a == "pause" {
            ensure!(!b.guard, "Resume when the network restriction ends.");
            self.state["paused"] = json!(self.state["paused"] != true)
        }
        if a == "stop" {
            b.stop = true;
            self.state["paused"] = json!(false);
        }
        self.send(json!({"op":a,"paused":if a=="transferPause"{&q["paused"]}else{&self.state["paused"]},"source":q["value"]}))
    }
    pub fn drive(&mut self) -> Result<()> {
        let guard = !s(&self.state["hold"]).is_empty();
        let b = self.batch.as_mut().unwrap();
        if b.guard != guard {
            b.guard = guard;
            self.send(json!({"op":"guard","paused":guard}))?;
            return Ok(());
        }
        if self
            .tasks
            .iter()
            .any(|x| matches!(x.as_str(), "begin" | "item" | "end"))
        {
            return Ok(());
        }
        if b.stop || b.index == b.queue.len() {
            return self.task("end", V::Null);
        }
        if guard || self.state["paused"] == true {
            return Ok(());
        }
        if b.next > now() {
            self.state["status"] = json!(format!("Next job in {} seconds", b.next - now()));
            return Ok(());
        }
        let src = b.queue[b.index].clone();
        self.state["active"] = src.clone();
        self.state["percent"] = json!("0%");
        self.state["status"] = json!(format!("Video {} of {}", b.index + 1, b.queue.len()));
        let index = b.index;
        self.task("item", json!(index))
    }
    fn item_done(&mut self, v: &V, ok: bool) -> Result<()> {
        let b = self.batch.as_mut().context("No active batch")?;
        let src = &b.queue[b.index];
        if ok {
            if b.origin.is_none() {
                self.state["queue"]
                    .as_array_mut()
                    .unwrap()
                    .retain(|x| x != src);
            }
            for link in list(&v["links"]) {
                let links = s(&self.state["links"]);
                if !links.lines().any(|x| x == s(&link)) {
                    self.state["links"] = json!(format!("{}\n{}", links, s(&link)).trim());
                }
            }
        } else {
            b.failed += 1;
        }
        b.index += 1;
        b.next = now() + 60 * n(&b.cfg["throttle"]).clamp(0, 120);
        let elapsed = b.started.elapsed().as_secs() as usize;
        self.state["eta"] = json!(format!(
            "About {} min left",
            ((b.queue.len() - b.index) * elapsed / b.index).div_ceil(60)
        ));
        self.save()
    }
    pub fn finish(&mut self, completed: bool) -> Result<()> {
        let Some(b) = self.batch.take() else {
            return Ok(());
        };
        let ok = completed && !b.stop && b.failed == 0 && b.index == b.queue.len();
        let status = if ok {
            "Finished"
        } else if b.stop {
            "Stopped"
        } else {
            "Failed"
        };
        let text = format!(
            "{status} · {} of {} videos completed",
            b.index - b.failed,
            b.queue.len()
        );
        self.state["status"] = json!(text);
        self.state["active"] = json!("");
        self.state["paused"] = json!(false);
        self.state["eta"] = json!("");
        self.dirty = true;
        if self.cfg["notifications"] == true {
            self.state["toast"] = json!(format!("{}|{text}", Local::now().timestamp_millis()))
        }
        if let Some(id) = b.origin {
            if id.is_number() {
                self.db.execute(
                    "UPDATE jobs SET state=? WHERE id=? AND state='Running'",
                    params![if ok { "Posted" } else { "Review" }, n(&id)],
                )?;
            } else if ok {
                if let Some(f) = self.cfg["channels"]
                    .as_array_mut()
                    .unwrap()
                    .iter_mut()
                    .find(|f| f["url"] == id)
                {
                    f["enabled"] = json!(true);
                    increment(f);
                }
            }
        }
        if ok {
            let mut times = list(&self.state["jobTimes"]);
            times.push(json!(b.started.elapsed().as_secs() / b.index as u64));
            if times.len() > 12 {
                times.remove(0);
            }
            self.state["jobTimes"] = json!(times);
        }
        self.db.execute(
            "INSERT INTO events(stamp,status,detail) VALUES(?,?,?)",
            params![stamp(), status, text],
        )?;
        self.save()
    }
    pub fn reply(&mut self, msg: V) -> Result<()> {
        let op = s(&msg["op"]);
        let v = &msg["result"];
        let err = s(&msg["error"]);
        if op == "progress" {
            if let Some(message) = v["status"].as_str() {
                let log = format!("{}\n{message}", s(&self.state["activity"]));
                self.state["activity"] = json!(log
                    .chars()
                    .rev()
                    .take(3000)
                    .collect::<String>()
                    .chars()
                    .rev()
                    .collect::<String>());
            }
            for k in ["percent", "status", "transfers", "updateText"] {
                if !v[k].is_null() {
                    self.state[k] = v[k].clone()
                }
            }
            return Ok(());
        }
        if !self.tasks.iter().any(|t| t == op) {
            return Ok(());
        }
        self.tasks.retain(|k| k != op);
        if op == "release" {
            self.state["checking"] = json!(false);
        }
        if matches!(op, "login" | "signOut" | "identity") {
            self.state["login"] = V::Null
        }
        if !err.is_empty() {
            self.state["noticeId"] = json!(n(&self.state["noticeId"]) + 1);
            self.state["notice"] = json!(err);
            self.state["activity"] = json!(format!("{}\n{err}", s(&self.state["activity"]))
                .chars()
                .rev()
                .take(3000)
                .collect::<String>()
                .chars()
                .rev()
                .collect::<String>());
            if matches!(op, "release" | "install") {
                self.state["updateText"] = json!(err);
            }
            if op == "item" {
                return self.item_done(v, false);
            }
            if matches!(op, "begin" | "end") {
                return self.finish(false);
            }
            return Ok(());
        }
        match op {
            "begin" => return Ok(()),
            "item" => return self.item_done(v, true),
            "end" => return self.finish(true),
            "login" => {
                let key = s(&v["key"]);
                self.state["accounts"][key] = json!(stamp());
                self.state["identities"][key] = v["identity"].clone();
                self.cfg["profile"] = v["profile"].clone();
                self.cfg["browser"] = v["browser"].clone();
                self.cfg["setup_complete"] = json!(true);
                self.state["notice"] = json!("Sign-in verified.");
            }
            "signOut" => {
                for k in ["accounts", "identities"] {
                    self.state[k]
                        .as_object_mut()
                        .unwrap()
                        .retain(|key, _| !key.starts_with(s(v)))
                }
                self.state["notice"] = json!("Signed out on this device.");
            }
            "identity" => {
                let key = s(&v["key"]);
                if self.state["identities"][key].is_null() {
                    self.state["identities"][key] = json!({})
                }
                merge(&mut self.state["identities"][key], &v["identity"]);
                self.state["notice"] = json!("Local profile saved.");
            }
            "analytics" => {
                self.state["metrics"] = v["metrics"].clone();
                self.state["highlights"] = v["highlights"].clone();
                self.state["refreshed"] = json!(stamp());
                self.state["notice"] = json!("Metrics updated.");
                for row in list(&v["audience"]) {
                    let acc = &mut self.state["audience"][s(&row[0])];
                    acc["name"] = row[1].clone();
                    acc["days"][Local::now().date_naive().to_string()] = row[2].clone();
                }
            }
            "release" => {
                self.state["offer"] = v.clone();
                self.state["updateText"] = json!(if v["version"].is_string() {
                    format!("v{} available", s(&v["version"]))
                } else {
                    "No matching release available.".into()
                });
                self.state["notice"] = self.state["updateText"].clone();
            }
            "install" => self.exit = true,
            "startup" | "registry" => self.state["startup"] = v.clone(),
            "versions" => self.state["versions"] = v.clone(),
            "cleanup" | "storage" => {
                self.state["savings"] = v.clone();
                if op == "cleanup" {
                    self.state["notice"] = json!("Expired temporary files removed.");
                }
            }
            "follow" => {
                let mut f = self.video();
                merge(&mut f, v);
                ensure!(
                    !list(&self.cfg["channels"])
                        .iter()
                        .any(|x| x["url"] == f["url"]),
                    "Already following."
                );
                self.task(&format!("profile:{}", s(&f["url"])), f["url"].clone())?;
                self.cfg["channels"].as_array_mut().unwrap().push(f);
                self.state["notice"] = json!("Following. Review new videos before posting.");
            }
            "channel" => {
                if v["video"].is_string() && !self.blocked() {
                    if let Some(f) = self.cfg["channels"]
                        .as_array_mut()
                        .unwrap()
                        .iter_mut()
                        .find(|f| f["url"] == v["url"] && f["enabled"] == true)
                    {
                        if f["review"] == true {
                            increment(f);
                            if n(&self.state["options"]["minimum"])
                                > list(&self.state["queue"]).len() as i64
                            {
                                self.add(s(&v["video"]));
                            } else {
                                self.cfg["pending"]
                                    .as_array_mut()
                                    .unwrap()
                                    .push(v["video"].clone());
                            }
                        } else {
                            f["enabled"] = json!(false);
                            let rule = f.clone();
                            self.save()?;
                            self.start(vec![v["video"].clone()], rule, Some(v["url"].clone()))?;
                        }
                    }
                }
            }
            "export" | "backup" | "diagnostics" => {
                self.state["notice"] = json!(format!("Saved {}", s(v)))
            }
            _ if op.starts_with("preview:") => {
                let x = &op[8..];
                self.state["images"][x] = v[0].clone();
                self.state["details"][x] = json!({"seconds":v[1],"title":v[2]});
                return Ok(());
            }
            _ if op.starts_with("profile:") => {
                self.db
                    .execute("REPLACE INTO prefs VALUES(?,?)", params![op, v.to_string()])?;
                self.dirty = true;
                return Ok(());
            }
            _ => return Ok(()),
        }
        self.save()
    }
}
fn increment(f: &mut V) {
    let today = Local::now().date_naive().to_string();
    f["count"] = json!(if f["day"] == today {
        n(&f["count"]) + 1
    } else {
        1
    });
    f["day"] = json!(today);
}
