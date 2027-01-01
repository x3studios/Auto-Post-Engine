use super::*;
use commands::{file, key, remote};
fn pick(span: i64) -> i64 {
    Local::now().timestamp_subsec_nanos() as i64 % span
}
fn due(v: &V) -> i64 {
    v.as_f64().unwrap_or_default() as i64
}
pub fn quiet(o: &V, h: i64) -> bool {
    let (a, b) = (n(&o["quietStart"]), n(&o["quietEnd"]));
    o["quiet"] == true
        && if a <= b {
            a <= h && h < b
        } else {
            h >= a || h < b
        }
}
impl Engine {
    pub fn calendar(&mut self, q: &V) -> Result<()> {
        let val = s(&q["value"]);
        let current = Local::now().naive_local();
        if q["action"] == "schedule" {
            let platform = s(&q["target"]);
            ensure!(
                matches!(platform, "youtube" | "tiktok") && (remote(val) || file(val)),
                "Choose a video and destination."
            );
            let mut date = NaiveDateTime::parse_from_str(s(&q["when"]), "%Y-%m-%dT%H:%M")?;
            let preset = s(&q["preset"]);
            if preset != "custom" {
                let (a, b) = if preset == "evenings" {
                    (18, 22)
                } else {
                    (n(&q["start"]), n(&q["end"]))
                };
                ensure!(0 <= a && a < b && b <= 24, "Invalid window");
                while match preset {
                    "weekdays" => date.weekday().number_from_monday() > 5,
                    "weekends" => date.weekday().number_from_monday() < 6,
                    _ => false,
                } {
                    date += Days::days(1)
                }
                date = date.date().and_hms_opt(a as u32, 0, 0).unwrap()
                    + Days::minutes(pick((b - a) * 60));
            }
            ensure!(date > current, "Choose a future time.");
            date += Days::minutes(pick(n(&q["jitter"]).clamp(0, 1440) + 1));
            let mut options = self.video();
            merge(&mut options, &self.state["edits"][val]);
            options["platform"] = json!(platform);
            options["profile"] = q["profile"].clone();
            options["keep_full"] = json!(true);
            options["autodel"] = json!(false);
            let changed=self.db.execute("INSERT INTO jobs(source,identity,target,due,options,state) SELECT ?1,?2,?3,?4,?5,'Pending' WHERE NOT EXISTS(SELECT 1 FROM jobs WHERE identity=?2 AND target=?3 AND state!='Cancelled')",params![val,key(val),platform,date.to_string(),options.to_string()])?;
            ensure!(changed == 1, "Already scheduled for that destination.");
            self.state["notice"] = json!("Post scheduled. Keep the app running.");
        } else if q["action"] == "move" {
            let day = chrono::NaiveDate::parse_from_str(s(&q["day"]), "%F")?;
            let prev: String = self.db.query_row(
                "SELECT due FROM jobs WHERE id=? AND state='Pending'",
                [val],
                |r| r.get(0),
            )?;
            let new = day.and_time(NaiveDateTime::parse_from_str(&prev, "%F %T")?.time());
            ensure!(new > current, "Choose a future date.");
            self.db.execute(
                "UPDATE jobs SET due=? WHERE id=?",
                params![new.to_string(), val],
            )?;
        } else {
            self.db.execute(
                "UPDATE jobs SET state='Cancelled' WHERE id=? AND state IN ('Pending','Review')",
                [val],
            )?;
        }
        Ok(())
    }
    pub fn video(&self) -> V {
        let mut v = self.cfg.clone();
        for k in ["channels", "pending", "dismissed", "presets"] {
            v.as_object_mut().unwrap().remove(k);
        }
        v
    }
    pub fn blocked(&self) -> bool {
        !s(&self.state["hold"]).is_empty()
            || quiet(&self.state["options"], Local::now().hour() as i64)
    }
    fn reserve(&mut self) -> Result<bool> {
        let time = Local::now().naive_local();
        let today = time.date().to_string();
        let tx = self
            .db
            .transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
        let policy = s(&self.state["options"]["missed"]);
        if matches!(policy, "skip" | "reschedule") {
            let count=tx.execute(if policy=="skip"{"UPDATE jobs SET state='Skipped' WHERE state='Pending' AND due<?1"}else{"UPDATE jobs SET due=date(?2,CASE WHEN time(due)<=time(?2) THEN '+1 day' ELSE '+0 day' END)||' '||time(due) WHERE state='Pending' AND due<?1"},
 rusqlite::params_from_iter([(time-Days::minutes(15)).format("%F %T").to_string(),time.format("%F %T").to_string()].into_iter().take(if policy=="skip"{1}else{2})))?;
            self.dirty |= count > 0;
        }
        let chosen=tx.query_row("SELECT id,source,options FROM jobs j WHERE state='Pending' AND due<=? AND (SELECT count(*) FROM jobs WHERE target=j.target AND started=?)<CASE target WHEN 'youtube' THEN ? WHEN 'tiktok' THEN ? ELSE 0 END ORDER BY due,id LIMIT 1",params![stamp(),today,n(&self.state["youtube"]),n(&self.state["tiktok"])],|r|Ok((r.get::<_,i64>(0)?,r.get::<_,String>(1)?,r.get::<_,String>(2)?))).optional()?;
        if let Some((id, src, opts)) = chosen {
            tx.execute(
                "UPDATE jobs SET state='Running',started=? WHERE id=?",
                params![today, id],
            )?;
            tx.commit()?;
            self.dirty = true;
            let cfg: V = serde_json::from_str(&opts)?;
            if let Err(e) = self.start(vec![json!(src)], cfg, Some(json!(id))) {
                self.db
                    .execute("UPDATE jobs SET state='Review' WHERE id=?", [id])?;
                return Err(e);
            }
            return Ok(true);
        }
        tx.commit()?;
        Ok(false)
    }
    fn scan(&mut self) -> Result<()> {
        let folder = s(&self.state["options"]["watch"]).to_string();
        if folder.is_empty() {
            return Ok(());
        }
        let mut changed = false;
        for f in fs::read_dir(folder)?.flatten() {
            let path = f.path();
            let src = path.to_string_lossy();
            if !file(&src) {
                continue;
            }
            let m = f.metadata()?;
            if m.len() == 0 || m.modified()?.elapsed().unwrap_or_default().as_secs() < 10 {
                continue;
            }
            if !self.state["watched"][src.as_ref()].is_null() {
                continue;
            }
            if !self
                .hist
                .prepare("SELECT 1 FROM posted_videos WHERE url=?")?
                .exists([src.as_ref()])?
            {
                self.add(&src);
            }
            self.state["watched"][src.as_ref()] = json!(m.len());
            changed = true;
        }
        if changed {
            self.save()?;
        }
        Ok(())
    }
    pub fn periodic(&mut self) -> Result<()> {
        let t = now();
        let o = self.state["options"].clone();
        self.state["checkWait"] = json!(self.wait());
        self.state["hold"] = if o["guard"] == true && t >= self.override_until {
            json!(self.condition)
        } else {
            json!("")
        };
        if self.smoke {
            return Ok(());
        }
        if self.batch.is_some() {
            self.drive()?;
        }
        if t >= self.maintenance {
            self.maintenance = t + 86400;
            if self.cfg["auto_update"] == true {
                self.task("versions", V::Null)?;
            }
            self.task("storage", json!(o["cleanup"] == true && self.idle()))?;
            for f in list(&self.cfg["channels"]) {
                self.task(&format!("profile:{}", s(&f["url"])), f["url"].clone())?;
            }
        }
        if t >= self.metrics {
            self.metrics = t + 3600;
            if o["refresh"] == true && !s(&self.state["links"]).is_empty() {
                self.task("analytics", self.state["links"].clone())?;
            }
        }
        if !self.idle() {
            return Ok(());
        }
        if self.cfg["auto_update"] == true
            && self.state["checking"] != true
            && t - due(&self.state["lastReleaseCheck"]) >= 86400
        {
            self.check("check")?;
        }
        if self.state["offer"]["url"].is_string()
            && o["idle"] == true
            && self.state["offer"]["action"] == "check"
            && self.state["offer"]["tried"] != true
        {
            self.state["offer"]["tried"] = json!(true);
            self.install()?;
            return Ok(());
        }
        if t >= self.watch {
            self.watch = t + 10;
            if self.scan().is_err() {
                self.state["notice"] = json!("Watch folder unavailable.")
            }
            let mut sources = list(&self.state["queue"]);
            sources.truncate(20);
            sources.extend(
                list(&self.state["history"])
                    .into_iter()
                    .take(8)
                    .map(|v| v[5].clone()),
            );
            let mut images = list(&self.state["queue"]);
            images.extend_from_slice(&sources);
            for k in ["images", "details"] {
                self.state[k]
                    .as_object_mut()
                    .unwrap()
                    .retain(|x, _| images.contains(&json!(x)));
            }
            for src in sources {
                let path = s(&src);
                if !remote(path)
                    && file(path)
                    && !self.previews.contains(&path.to_owned())
                    && self.state["images"][path].is_null()
                {
                    self.previews.push(path.into());
                    self.task(&format!("preview:{path}"), src)?;
                }
            }
            self.dirty = true;
        }
        if self.blocked() {
            return Ok(());
        }
        if list(&self.state["jobs"])
            .iter()
            .any(|j| j["state"] == "Pending" && s(&j["due"]) <= stamp().as_str())
            && self.reserve()?
        {
            return Ok(());
        }
        let h = Local::now().hour() as i64;
        for f in self.cfg["channels"].as_array_mut().unwrap() {
            if f["enabled"] != true || due(&f["due"]) > t {
                continue;
            }
            if n(&f["daily"]) > 0
                && f["day"] == Local::now().date_naive().to_string()
                && n(&f["count"]) >= n(&f["daily"])
            {
                continue;
            }
            if let Some((a, b)) = s(&f["window"]).split_once('-') {
                if h < a.parse()? || h >= b.parse()? {
                    continue;
                }
            }
            f["due"] = json!(t + n(&f["hours"]).max(1) * 3600);
            let rule = f.clone();
            self.save()?;
            self.task(
                "channel",
                json!([
                    rule,
                    self.state["queue"],
                    self.cfg["pending"],
                    self.cfg["dismissed"]
                ]),
            )?;
            break;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn missed_and_daily_limits() -> super::Result<()> {
        crate::tests::isolated(|e| {
            e.db.execute_batch("INSERT INTO jobs(source,identity,target,due,options,state) VALUES('clip','clip','youtube','2020-01-01 10:00:00','{}','Pending')")?;
            e.state["options"]["missed"] = serde_json::json!("reschedule");
            assert!(!e.reserve()?);
            e.refresh()?;
            assert!(super::s(&e.state["jobs"][0]["due"]) > super::stamp().as_str());
            e.db.execute("UPDATE jobs SET due='2020-01-01 10:00:00'", [])?;
            e.state["options"]["missed"] = serde_json::json!("skip");
            assert!(!e.reserve()?);
            e.refresh()?;
            assert_eq!(e.state["jobs"][0]["state"], "Skipped");
            e.db.execute("UPDATE jobs SET state='Pending'", [])?;
            e.state["options"]["missed"] = serde_json::json!("catch up");
            e.state["youtube"] = serde_json::json!(0);
            assert!(!e.reserve()?);
            Ok(())
        })
    }
}
