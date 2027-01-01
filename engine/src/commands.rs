use super::*;
pub fn target(st: &V) -> &'static str {
    let connected = |p: &str| {
        !st["accounts"][format!("{} · {} · {}", p, s(&st["profile"]), s(&st["browser"]))].is_null()
    };
    match (connected("youtube"), connected("tiktok")) {
        (true, true) => "both",
        (true, false) => "youtube",
        (false, true) => "tiktok",
        _ => "none",
    }
}
pub fn key(url: &str) -> String {
    let rest = url.split_once("://").map(|x| x.1).unwrap_or("");
    let (host, path) = rest.split_once('/').unwrap_or_default();
    let id = match host {
        "youtu.be" => Some(path),
        "www.youtube.com" | "youtube.com" | "m.youtube.com" => path
            .strip_prefix("shorts/")
            .or_else(|| path.strip_prefix("embed/"))
            .or_else(|| path.split(['?', '&']).find_map(|a| a.strip_prefix("v="))),
        "tiktok.com" | "www.tiktok.com" => {
            if let Some((_, v)) = path.split_once("/video/") {
                return format!("tt:{}", v.split(['?', '#', '/']).next().unwrap_or_default());
            } else {
                None
            }
        }
        _ => None,
    };
    if let Some(i) = id {
        format!(
            "yt:{}",
            i.split(['?', '&', '#', '/']).next().unwrap_or_default()
        )
    } else {
        url.into()
    }
}
pub fn file(src: &str) -> bool {
    Path::new(src).is_file()
        && ["mp4", "m4v", "webm", "mov", "mkv", "avi", "flv", "ts"].contains(
            &Path::new(src)
                .extension()
                .unwrap_or_default()
                .to_string_lossy()
                .to_lowercase()
                .as_str(),
        )
}
pub fn remote(src: &str) -> bool {
    src.starts_with("https://") || src.starts_with("http://")
}
fn fields(dst: &mut V, src: &V, names: &str) {
    for k in names.split_whitespace() {
        if !src[k].is_null() {
            dst[k] = src[k].clone()
        }
    }
}
impl Engine {
    pub fn add(&mut self, src: &str) -> bool {
        if !(remote(src) || file(src))
            || list(&self.state["queue"])
                .iter()
                .any(|x| key(s(x)) == key(src))
        {
            return false;
        }
        self.state["queue"].as_array_mut().unwrap().push(json!(src));
        true
    }
    pub fn command(&mut self, q: V) -> Result<()> {
        let a = s(&q["action"]);
        let val = s(&q["value"]);
        let src = json!(val);
        if !matches!(a, "conditions" | "queuePrefs" | "preview" | "setup") {
            self.state["notice"] = json!("")
        }
        if matches!(
            a,
            "run"
                | "retryDownload"
                | "login"
                | "setup"
                | "queuePrefs"
                | "signOut"
                | "identity"
                | "delete"
                | "video"
                | "bulk"
                | "drop"
                | "add"
                | "rule"
                | "follow"
                | "toggle"
                | "unfollow"
                | "order"
                | "undo"
                | "pin"
                | "restore"
                | "loadList"
                | "visibility"
                | "cleanup"
                | "accept"
                | "resolve"
                | "custom"
        ) {
            ensure!(self.idle(), "Wait for the current operation to finish.");
        }
        let mut queue = list(&self.state["queue"]);
        match a {
            "exit" => {
                ensure!(self.batch.is_none(), "Stop the batch before exiting.");
                self.exit = true;
                return Ok(());
            }
            "pause" | "stop" | "transferPause" | "cancelLogin" => return self.control(a, &q),
            "conditions" => {
                self.condition = val.into();
                return Ok(());
            }
            "continue" => {
                self.override_until = now() + 3600;
                return Ok(());
            }
            "run" | "retryDownload" => {
                ensure!(
                    target(&self.state) == val && q["profile"] == self.cfg["profile"],
                    "Destination changed. Review your accounts."
                );
                ensure!(
                    !self.blocked(),
                    "Waiting for quiet hours or network restrictions to end."
                );
                if a == "retryDownload" {
                    ensure!(
                        queue.contains(&q["source"])
                            && list(&self.state["transfers"])
                                .iter()
                                .any(|t| t["source"] == q["source"]
                                    && matches!(s(&t["status"]), "Failed" | "Cancelled")),
                        "Retry unavailable."
                    );
                    queue = vec![q["source"].clone()];
                }
                let mut cfg = self.cfg.clone();
                cfg["platform"] = src;
                return self.start(queue, cfg, None);
            }
            "add" | "drop" | "loadList" | "restore" | "accept" | "dismiss" => {
                let items = match a {
                    "add" => val.split_whitespace().map(|x| json!(x)).collect(),
                    "drop" => list(&q["sources"]),
                    "loadList" => list(&self.state["playlists"][val]),
                    "restore" => {
                        ensure!(list(&self.state["removed"]).contains(&src), "Unavailable");
                        vec![src]
                    }
                    _ => {
                        ensure!(!list(&self.cfg["pending"]).is_empty(), "Inbox empty");
                        let v = self.cfg["pending"].as_array_mut().unwrap().remove(0);
                        self.cfg["dismissed"]
                            .as_array_mut()
                            .unwrap()
                            .push(json!(key(s(&v))));
                        if a == "accept" {
                            vec![v]
                        } else {
                            vec![]
                        }
                    }
                };
                let count = items.iter().filter(|v| self.add(s(v))).count();
                let queued = list(&self.state["queue"]);
                self.state["removed"]
                    .as_array_mut()
                    .unwrap()
                    .retain(|x| !queued.contains(x));
                if a != "dismiss" {
                    self.state["notice"] = json!(format!(
                        "Added {count}. Duplicates and missing files skipped."
                    ));
                }
            }
            "delete" | "undo" => {
                let mut removed = list(&self.state["removed"]);
                if a == "delete" {
                    let selection = list(&q["sources"]);
                    self.undo = queue
                        .iter()
                        .cloned()
                        .enumerate()
                        .filter(|(_, v)| selection.contains(v))
                        .collect();
                    for (i, v) in self.undo.iter().rev() {
                        queue.remove(*i);
                        removed.retain(|x| x != v);
                        removed.insert(0, v.clone());
                    }
                    removed.truncate(40);
                    self.state["notice"] =
                        json!(format!("{} removed from queue.", self.undo.len()));
                } else {
                    for (i, v) in self.undo.drain(..) {
                        if !queue.contains(&v) {
                            queue.insert(i.min(queue.len()), v)
                        }
                    }
                    removed.retain(|v| !queue.contains(v));
                }
                self.state["removed"] = json!(removed);
                self.state["queue"] = json!(queue)
            }
            "order" | "pin" => {
                let mut pins = list(&self.state["pins"]);
                if a == "order" {
                    let order = list(&q["sources"]);
                    ensure!(
                        queue.len() == order.len() && queue.iter().all(|v| order.contains(v)),
                        "Queue changed."
                    );
                    queue = order;
                } else if pins.contains(&src) {
                    pins.retain(|x| x != &src)
                } else if queue.contains(&src) {
                    pins.push(src)
                }
                queue.sort_by_key(|v| !pins.contains(v));
                self.state["pins"] = json!(pins);
                self.state["queue"] = json!(queue);
            }
            "playlist" => {
                let items = list(&q["sources"]);
                queue.retain(|v| items.is_empty() || items.contains(v));
                ensure!(
                    !val.trim().is_empty() && !queue.is_empty(),
                    "Choose a name and videos."
                );
                self.state["playlists"][val] = json!(queue);
            }
            "forgetList" => {
                self.state["playlists"].as_object_mut().unwrap().remove(val);
            }
            "bulk" | "custom" => {
                for x in queue {
                    if (a == "custom" && x == src)
                        || (a == "bulk" && list(&q["sources"]).contains(&x))
                    {
                        let edit = &mut self.state["edits"][s(&x)];
                        if edit.is_null() {
                            *edit = json!({})
                        }
                        if a == "bulk" {
                            fields(edit, &q, "title tags description")
                        } else {
                            for k in [
                                "dur",
                                "quality",
                                "layout_mode",
                                "keep_full",
                                "normalise",
                                "crop",
                            ] {
                                if q["reset"] == true {
                                    edit.as_object_mut().unwrap().remove(k);
                                } else if !q[k].is_null() {
                                    edit[k] = q[k].clone();
                                }
                            }
                        }
                    }
                }
            }
            "schedule" | "move" | "cancel" => self.calendar(&q)?,
            "settings" => {
                for k in ["youtube", "tiktok"] {
                    self.state[k] = json!(n(&q[k]).clamp(1, 100));
                }
                self.cfg["notifications"] = q["notify"].clone();
                self.cfg["background"] = q["tray"].clone();
                self.cfg["auto_update"] = q["update"].clone();
                self.state["notice"] = json!("Preferences saved.");
            }
            "options" => {
                for (k, v) in self.state["options"].as_object_mut().unwrap() {
                    if !q[k].is_null() && std::mem::discriminant(v) == std::mem::discriminant(&q[k])
                    {
                        *v = q[k].clone();
                    }
                }
                self.state["notice"] = json!("Preferences saved.");
                self.task("advanced", self.state["options"]["advanced"].clone())?;
            }
            "video" => {
                fields(
                    &mut self.cfg,
                    &q,
                    "crop speed dedup keep_full thumbnail normalise encoder layout_mode",
                );
                for k in ["dur", "quality", "throttle"] {
                    self.cfg[k] = json!(n(&q[k]));
                }
            }
            "visibility" => {
                ensure!(
                    matches!(val, "public" | "private" | "unlisted"),
                    "Unknown visibility"
                );
                self.cfg["visibility"] = src.clone();
                for f in self.cfg["channels"].as_array_mut().unwrap() {
                    f["visibility"] = src.clone()
                }
            }
            "setup" | "queuePrefs" => {
                fields(&mut self.cfg, &q, "profile browser");
                if a == "setup" {
                    self.cfg["setup_complete"] = json!(true)
                }
            }
            "resolve" => {
                let t = &q["attempt"];
                self.hist.execute(if q["posted"]==true{"UPDATE post_attempts SET state='Posted' WHERE source=? AND target=? AND slot=? AND part=? AND state='Review'"}else{"DELETE FROM post_attempts WHERE source=? AND target=? AND slot=? AND part=? AND state='Review'"},params![s(&t[0]),s(&t[1]),s(&t[2]),n(&t[3])])?;
            }
            "login" | "signOut" | "identity" => {
                if a == "login" {
                    ensure!(matches!(val, "youtube" | "tiktok"), "Unknown platform");
                } else {
                    ensure!(
                        !self.state["accounts"][val].is_null(),
                        "Account unavailable"
                    );
                }
                self.task(a, q.clone())?;
                self.state["login"] = json!([val, q["profile"], q["browser"]]);
            }
            "follow" => self.task("follow", q.clone())?,
            "toggle" | "rule" | "unfollow" => {
                let channels = self.cfg["channels"].as_array_mut().unwrap();
                if a == "unfollow" {
                    channels.retain(|f| f["url"] != src)
                } else if let Some(f) = channels.iter_mut().find(|f| f["url"] == src) {
                    if a == "toggle" {
                        f["enabled"] = json!(f["enabled"] != true)
                    } else {
                        fields(f,&q,"hours daily review profile platform include exclude length window mode")
                    }
                    f["due"] = json!(now() + 3600 * n(&f["hours"]));
                }
            }
            "preview" => self.task(&format!("preview:{val}"), src)?,
            "analytics" => {
                self.task("analytics", src.clone())?;
                self.state["links"] = src;
                self.state["notice"] = json!("Refreshing metrics…");
            }
            "check" | "repair" | "rollback" => self.check(a)?,
            "install" => self.install()?,
            "export" => {
                let mut args = q.clone();
                args["metrics"] = self.state["metrics"].clone();
                self.task(a, args)?;
            }
            "startup" | "backup" | "diagnostics" | "hashtags" | "cleanup" => {
                self.task(a, q.clone())?
            }
            _ => bail!("Unknown command"),
        }
        self.save()
    }
    pub fn idle(&self) -> bool {
        self.batch.is_none()
            && self.state["login"].is_null()
            && !self
                .tasks
                .iter()
                .any(|k| matches!(k.as_str(), "channel" | "install"))
    }
    pub fn check(&mut self, action: &str) -> Result<()> {
        ensure!(
            !self.state["checking"].as_bool().unwrap_or_default()
                && !self.tasks.iter().any(|k| k == "install"),
            "Update already in progress."
        );
        if action == "check" {
            ensure!(self.wait() == 0, "Check again in {} seconds.", self.wait());
            self.state["lastReleaseCheck"] = json!(now());
            self.save()?;
        }
        self.task("release", json!([self.state["options"]["channel"], action]))?;
        self.state["checking"] = json!(true);
        self.state["offer"] = json!({});
        self.state["updateText"] = json!("Checking for updates…");
        Ok(())
    }
    pub fn wait(&self) -> i64 {
        let diff = now() - self.state["lastReleaseCheck"].as_f64().unwrap_or_default() as i64;
        if diff < 0 {
            0
        } else {
            (60 - diff).max(0)
        }
    }
    pub fn install(&mut self) -> Result<()> {
        ensure!(
            self.idle() && self.state["offer"]["url"].is_string(),
            "Wait until idle and check for updates."
        );
        self.task("install", self.state["offer"].clone())
    }
}
