use crate::forecast::{self, Study};
use crate::market::{self, Market};
use crate::{Campaign, Dag, Trial, decode_message, wire::LIMIT};
use reqwest::{Client, Url};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::path::Path;
use std::process::Child;
#[cfg(unix)]
use std::process::{Command, Stdio};
use std::time::Duration;
use tokio::runtime::{Builder, Runtime};
use tokio::task::spawn_blocking;

pub mod authoring;
#[cfg(unix)]
mod handshake;
mod references;

#[derive(Debug, Clone, Eq, PartialEq, Serialize, Deserialize)]
pub struct Failure {
    pub stage: String,
    pub error: String,
    pub next: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub context: Option<Box<Value>>,
}

impl Failure {
    pub fn at(stage: &str, error: &str, remedy: &str) -> Self {
        Self {
            stage: stage.into(),
            error: error.into(),
            next: remedy.into(),
            context: None,
        }
    }
    pub(crate) fn with(mut self, context: Value) -> Self {
        self.context = Some(Box::new(context));
        self
    }
    pub fn invalid() -> Self {
        Self::at(
            "input",
            "invalid_input",
            "Check the request fields, identifiers and operation versions.",
        )
    }
    fn settings() -> Self {
        Self::at(
            "profile",
            "invalid_configuration",
            "Check the private deployment profile.",
        )
    }
    pub(crate) fn broken() -> Self {
        Self::at(
            "transport",
            "invalid_response",
            "Verify the version of the configured service.",
        )
    }
    fn startup() -> Self {
        Self::at(
            "launcher",
            "startup_failed",
            "Check the installed qmtl-runtime command and project path.",
        )
    }
    fn network(write: bool) -> Self {
        if write {
            Self::at(
                "gateway",
                "outcome_unknown",
                "Look up the original request before retrying the same ID.",
            )
        } else {
            Self::at(
                "transport",
                "connection_failed",
                "Check the configured address and service readiness.",
            )
        }
    }
}

impl std::fmt::Display for Failure {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{} / {}. {}", self.stage, self.error, self.next)
    }
}

impl std::error::Error for Failure {}
type Result<T> = std::result::Result<T, Failure>;

fn identifier(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 80
        && value.as_bytes()[0].is_ascii_alphanumeric()
        && value
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'-' | b'_'))
}

#[derive(Clone, Eq, PartialEq, Debug)]
pub struct Id(String);

impl Id {
    pub fn parse(value: &str) -> Result<Self> {
        if !identifier(value) {
            return Err(Failure::invalid());
        }
        Ok(Self(value.to_owned()))
    }
    pub fn as_str(&self) -> &str {
        &self.0
    }
}

#[derive(Clone, Copy, Debug)]
pub enum Reference<'a> {
    Request(&'a Id),
    Run(&'a Id),
}

impl Reference<'_> {
    fn wire(self, op: &str) -> Value {
        match self {
            Self::Request(id) => json!({"op":op,"request_id":id.as_str()}),
            Self::Run(id) => json!({"op":op,"run":id.as_str()}),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "kebab-case")]
pub enum Mode {
    PseudoDistributed,
    Distributed,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Feed {
    Guided,
    Continuous,
}

impl Feed {
    fn name(&self) -> &'static str {
        match self {
            Self::Guided => "guided",
            Self::Continuous => "continuous",
        }
    }
}

// No Debug or Serialize implementation for a credential-bearing profile.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Profile {
    project: String,
    token: String,
    gateway: String,
    mode: Mode,
    #[serde(default)]
    requires: Vec<String>,
    ca_pem: Option<String>,
}

impl Profile {
    fn endpoint(&self, expected: Mode) -> Result<Url> {
        if self.mode != expected {
            return Err(Failure::at(
                "profile",
                "configuration_mismatch",
                "Use the matching deployment.",
            ));
        }
        if !identifier(&self.project)
            || !(24..=128).contains(&self.token.len())
            || !self
                .token
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_'))
        {
            return Err(Failure::settings());
        }
        let mut url = Url::parse(&self.gateway).map_err(|_| Failure::settings())?;
        let loopback = matches!(url.host_str(), Some("127.0.0.1" | "localhost"));
        if !matches!(url.scheme(), "https" | "http")
            || (url.scheme() == "http" && !loopback)
            || !url.username().is_empty()
            || url.password().is_some()
            || url.path() != "/"
            || url.query().is_some()
            || url.fragment().is_some()
            || url.host_str().is_none()
            || !self
                .gateway
                .trim_end_matches('/')
                .rsplit_once(':')
                .is_some_and(|(_, port)| port.parse::<u16>().is_ok_and(|v| v > 0))
        {
            return Err(Failure::settings());
        }
        url.set_path("/v1");
        Ok(url)
    }
}

fn response(data: &[u8]) -> Result<Value> {
    if data.len() as u64 > LIMIT {
        return Err(Failure::broken());
    }
    let mut obj = decode_message(data).map_err(|_| Failure::broken())?;
    match obj["ok"].as_bool() {
        Some(true) if obj["value"].is_object() => Ok(obj["value"].take()),
        Some(false) => Err(serde_json::from_value(obj).map_err(|_| Failure::broken())?),
        _ => Err(Failure::broken()),
    }
}

// Ownership moves exactly once, either to explicit close or to the reaper.
struct Owner(Option<Child>);

impl Owner {
    #[cfg(not(unix))]
    fn open(_project: &Path, _feed: Feed, _control: Option<&Path>) -> Result<(Self, Profile)> {
        Err(Failure::at(
            "launcher",
            "unsupported_capability",
            "Local supervision needs POSIX pipes. Connect with a deployment profile.",
        ))
    }

    #[cfg(unix)]
    fn open(project: &Path, feed: Feed, control: Option<&Path>) -> Result<(Self, Profile)> {
        let mut command = Command::new("qmtl-runtime");
        command
            .arg("local")
            .arg("--project")
            .arg(project)
            .arg("--feed")
            .arg(feed.name());
        if let Some(socket) = control {
            command.arg("--control").arg(socket);
        }
        use std::os::unix::process::CommandExt;
        command.process_group(0);
        let mut child = command
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .map_err(|_| Failure::startup())?;
        let pipe = child.stdout.take();
        let owner = Self(Some(child));
        let pipe = pipe.ok_or_else(Failure::startup)?;
        let line = handshake::read(pipe, Duration::from_secs(120))?;
        let profile = serde_json::from_value(response(&line)?).map_err(|_| Failure::settings())?;
        Ok((owner, profile))
    }

    fn shutdown(&mut self) -> Option<Child> {
        let mut child = self.0.take()?;
        // Only the supervisor reading this particular pipe can observe EOF.
        drop(child.stdin.take());
        Some(child)
    }

    fn finish(mut self) -> Result<()> {
        let mut child = self.shutdown().ok_or_else(Failure::startup)?;
        match child.wait() {
            Ok(status) if status.success() => Ok(()),
            _ => Err(Failure::at(
                "session",
                "shutdown_failed",
                "Check the local supervisor log before reopening the same project.",
            )),
        }
    }
}

impl Drop for Owner {
    fn drop(&mut self) {
        let Some(mut child) = self.shutdown() else {
            return;
        };
        // A failed handshake or a cancelled caller may drop an owner on
        // Tokio's only executor thread. Reap outside that execution path.
        if let Ok(handle) = tokio::runtime::Handle::try_current() {
            handle.spawn_blocking(move || {
                let _ = child.wait();
            });
        } else {
            let _ = child.wait();
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum State {
    Complete,
    Publishing,
    Following,
    Held(String),
    Campaign {
        status: String,
        active: bool,
        complete: bool,
    },
}

#[derive(Clone, Debug)]
pub struct Run {
    pub request: Id,
    pub run: Id,
    pub state: State,
    data: Value,
}

fn campaign_status(progress: &Value, receipt: &Value) -> Result<State> {
    let decision = &progress["decision"];
    let binding = &progress["binding"];
    let active = progress["allowed"].as_bool().ok_or_else(Failure::broken)?;
    let complete = progress["complete"].as_bool().ok_or_else(Failure::broken)?;
    let status = progress["state"]
        .as_str()
        .filter(|s| identifier(s))
        .ok_or_else(Failure::broken)?;
    if decision.is_null() {
        if active
            || complete
            || progress["orders"]
                .as_array()
                .is_none_or(|xs| !xs.is_empty())
        {
            return Err(Failure::broken());
        }
    } else if progress["trade"] != false
        || !progress["orders"].is_array()
        || decision["trade"] != false
        || !progress["proof"].as_str().is_some_and(identifier)
        || !decision["active"].is_boolean()
        || decision["revision"].as_u64().is_none_or(|v| v == 0)
        || ["run", "graph", "world", "project", "artifact"]
            .iter()
            .any(|k| binding[*k] != receipt[*k] || !binding[*k].is_string())
        || [
            "account",
            "slot",
            "policy",
            "placement",
            "execution",
            "load",
        ]
        .iter()
        .any(|k| binding[*k] != receipt["plan"][*k] || binding[*k].is_null())
        || (active
            && (decision["active"] != true
                || status != "reconciled"
                || !decision["reason"].is_null()
                || decision["goal"] != "record"
                || decision["phase"] != "reconciled"
                || binding["execution"] != "paper"))
        || (complete && decision["phase"] != "reconciled")
    {
        return Err(Failure::broken());
    }
    Ok(State::Campaign {
        status: status.to_owned(),
        active,
        complete,
    })
}

impl Run {
    fn parse(data: Value, reference: Reference<'_>, project: &str, lookup: bool) -> Result<Self> {
        let receipt = &data["receipt"];
        let progress = &data["progress"];
        let request = Id::parse(receipt["request_id"].as_str().ok_or_else(Failure::broken)?)?;
        let run = Id::parse(receipt["run"].as_str().ok_or_else(Failure::broken)?)?;
        let matches = match reference {
            Reference::Request(x) => &request == x,
            Reference::Run(x) => &run == x,
        };
        let grant = &data["grant"];
        let action = receipt["action"].as_str().ok_or_else(Failure::broken)?;
        let (world, domain) = match action {
            "fit" | "forecast" | "grade" if forecast::valid(receipt, progress) => {
                ("research", "research_data")
            }
            "publish" | "analyze" => ("research", "research_data"),
            "receive" if market::valid(receipt, progress) => ("research", "research_data"),
            "evaluate" | "simulate" | "withdraw" | "campaign"
                if progress["trading"] == false
                    && progress["allowed"].is_boolean()
                    && receipt["artifact"].as_str().is_some_and(identifier)
                    && (progress["complete"] != true || progress["stage"] == "reconciled") =>
            {
                ("paper", "recording")
            }
            _ => return Err(Failure::broken()),
        };
        if !matches
            || grant["domain"] != domain
            || grant["world"] != world
            || grant["action"] != if lookup { "lookup" } else { action }
            || grant["read"] != true
            || grant["version"].as_u64().is_none_or(|v| v == 0)
            || receipt["project"] != project
            || receipt["accepted"] != true
            || receipt["world"] != world
            || data["grant"]["trade"] != false
        {
            return Err(Failure::broken());
        }
        let state = match (progress["complete"].as_bool(), progress["state"].as_str()) {
            _ if action == "campaign" => campaign_status(progress, receipt)?,
            (Some(true), Some("complete" | "history_ready")) => State::Complete,
            (Some(false), Some("history_ready")) => State::Publishing,
            (Some(false), Some("following")) => State::Following,
            (Some(false), Some(reason)) if identifier(reason) && reason != "complete" => {
                State::Held(reason.into())
            }
            _ => return Err(Failure::broken()),
        };
        Ok(Self {
            request,
            run,
            state,
            data,
        })
    }
    pub fn value(&self) -> &Value {
        &self.data
    }
    pub fn into_value(self) -> Value {
        self.data
    }
}

/// Reuses the caller's Tokio runtime. No implicit address, mode or credentials.
pub struct AsyncSession {
    target: Profile,
    url: Url,
    client: Client,
    owner: Option<Owner>,
    paper: bool,
    authoring: bool,
    composition: bool,
    strategy_events: bool,
    strategy_reactions: bool,
    operations: bool,
    references: std::path::PathBuf,
    campaign: bool,
    forecast: bool,
    market: bool,
}

impl AsyncSession {
    async fn open(
        target: Profile,
        mode: Mode,
        owner: Option<Owner>,
        references: std::path::PathBuf,
    ) -> Result<Self> {
        let url = target.endpoint(mode)?;
        let mut builder = Client::builder()
            .tls_version_min(reqwest::tls::Version::TLS_1_2)
            .redirect(reqwest::redirect::Policy::none())
            .timeout(Duration::from_secs(8))
            .no_proxy();
        if let Some(pem) = target.ca_pem.as_ref() {
            if url.scheme() != "https"
                || pem.matches("-----BEGIN CERTIFICATE-----").count() != 1
                || pem.contains("PRIVATE KEY")
            {
                return Err(Failure::settings());
            }
            let root =
                reqwest::Certificate::from_pem(pem.as_bytes()).map_err(|_| Failure::settings())?;
            builder = builder.tls_certs_only([root]);
        }
        if target.requires.iter().any(String::is_empty) {
            return Err(Failure::settings());
        }
        let client = builder.build().map_err(|_| Failure::settings())?;
        let mut session = Self {
            paper: false,
            authoring: false,
            composition: false,
            strategy_events: false,
            strategy_reactions: false,
            operations: false,
            references,
            campaign: false,
            forecast: false,
            market: false,
            target,
            url,
            client,
            owner,
        };
        let peer = session.message(&json!({"op":"health"})).await?;
        if peer["project"] != session.target.project
            || peer["service"] != "gateway"
            || peer["mode"] != json!(mode)
            || peer["kernel"] != true
        {
            return Err(Failure::at(
                "gateway",
                "configuration_mismatch",
                "Verify the deployment and project.",
            ));
        }
        if peer["protocol"] != 2 {
            return Err(Failure::at(
                "gateway",
                "unsupported_protocol",
                "Verify the deployment protocol version.",
            ));
        }
        let features = peer["features"].as_array().ok_or_else(Failure::broken)?;
        if !std::iter::once("d1@1")
            .chain(session.target.requires.iter().map(String::as_str))
            .all(|feature| features.iter().any(|v| v == feature))
        {
            return Err(Failure::at(
                "gateway",
                "unsupported_capability",
                "Verify required features and deployment.",
            ));
        }
        session.composition = features.iter().any(|v| v == "strategy@3");
        session.strategy_events = features.iter().any(|v| v == "strategy-events@1");
        session.strategy_reactions = features.iter().any(|v| v == "strategy-reactions@1");
        session.operations = features.iter().any(|v| v == "operations@1");
        session.authoring = features.iter().any(|x| x == "authoring@1");
        session.forecast = features.iter().any(|x| x == "forecast@1");
        session.market = features.iter().any(|x| x == "market-receive@1");
        session.campaign = features.iter().any(|x| x == "campaign@1");
        session.paper = ["strategy@2", "recording@1"]
            .iter()
            .all(|f| features.iter().any(|x| x == *f));
        Ok(session)
    }
    pub async fn local(project: impl AsRef<Path>, feed: Feed) -> Result<Self> {
        Self::local_configured(project, feed, None).await
    }
    pub async fn local_configured(
        project: impl AsRef<Path>,
        feed: Feed,
        control: Option<std::path::PathBuf>,
    ) -> Result<Self> {
        let root = project.as_ref().to_owned();
        let local = root.clone();
        let (owner, target) = spawn_blocking(move || Owner::open(&root, feed, control.as_deref()))
            .await
            .map_err(|_| Failure::startup())??;
        let references = local.canonicalize().map_err(|_| Failure::settings())?;
        Self::open(target, Mode::PseudoDistributed, Some(owner), references).await
    }
    pub async fn connect(path: impl AsRef<Path>) -> Result<Self> {
        let path = path.as_ref();
        let metadata = path.symlink_metadata().map_err(|_| Failure::settings())?;
        if !metadata.is_file() || metadata.len() > LIMIT {
            return Err(Failure::settings());
        }
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            if metadata.permissions().mode() & 0o077 != 0 {
                return Err(Failure::settings());
            }
        }
        let bytes = std::fs::read(path).map_err(|_| Failure::settings())?;
        let target =
            serde_json::from_value(decode_message(&bytes).map_err(|_| Failure::settings())?)
                .map_err(|_| Failure::settings())?;
        let references = path
            .canonicalize()
            .map_err(|_| Failure::settings())?
            .parent()
            .ok_or_else(Failure::settings)?
            .to_owned();
        Self::open(target, Mode::Distributed, None, references).await
    }
    pub fn mode(&self) -> Mode {
        self.target.mode
    }
    pub fn project(&self) -> &str {
        &self.target.project
    }
    pub async fn message(&self, body: &Value) -> Result<Value> {
        let write = matches!(
            body["op"].as_str(),
            Some("submit" | "resume" | "unsubscribe")
        );
        let mut resp = self
            .client
            .post(self.url.clone())
            .header("X-Qmtl-Project", &self.target.project)
            .bearer_auth(&self.target.token)
            .json(body)
            .send()
            .await
            .map_err(|_| Failure::network(write))?;
        let status = resp.status();
        let mut raw = Vec::new();
        while let Some(chunk) = resp.chunk().await.map_err(|_| Failure::network(write))? {
            if (raw.len() + chunk.len()) as u64 > LIMIT {
                return Err(Failure::broken());
            }
            raw.extend_from_slice(&chunk);
        }
        let value = response(&raw)?;
        if !status.is_success() {
            return Err(Failure::broken());
        }
        Ok(value)
    }
    pub async fn ready(&self) -> Result<Value> {
        self.message(&json!({"op":"ready"})).await
    }
    pub async fn submit(&self, id: &Id, dag: &Dag) -> Result<Run> {
        self.submit_wire(id, &dag.wire(), "research").await
    }
    pub async fn study(&self, id: &Id, study: &Study) -> Result<Run> {
        self.submit_wire(id, study.wire(), "research").await
    }
    pub async fn run_strategy(&self, id: &Id, trial: &Trial) -> Result<Run> {
        self.submit_wire(id, &trial.wire(), "paper").await
    }
    pub async fn register_market(&self, id: &Id, market: &Market) -> Result<Run> {
        self.submit_wire(id, market.wire(), "research").await
    }
    pub async fn unsubscribe(&self, by: Reference<'_>) -> Result<Run> {
        let reply = self.message(&by.wire("unsubscribe")).await?;
        if reply["receipt"]["action"] != "receive" || reply["progress"]["complete"] != true {
            return Err(Failure::broken());
        }
        Run::parse(reply, by, self.project(), false)
    }
    pub async fn submit_campaign(&self, id: &Id, campaign: &Campaign) -> Result<Run> {
        self.submit_wire(id, &campaign.wire(), "paper").await
    }
    pub async fn withdraw(&self, id: &Id, run: &Id) -> Result<Run> {
        self.submit_wire(
            id,
            &json!({"kind":"withdraw","target":run.as_str()}),
            "paper",
        )
        .await
    }
    fn require_operations(&self) -> Result<()> {
        if self.operations {
            return Ok(());
        }
        Err(Failure::at(
            "operation",
            "unsupported_capability",
            "Use a Gateway with operations@1.",
        )
        .with(json!({"port":"operations@1"})))
    }
    fn check_strategy(&self, dag: &Value) -> Result<()> {
        use crate::strategy::composition::operations::contains_term;
        if dag["strategy"]["ir"] == 3 && !self.composition {
            return Err(Failure::at(
                "strategy",
                "unsupported_capability",
                "Use a Gateway with strategy@3.",
            )
            .with(json!({"port":"strategy@3"})));
        }
        if !self.strategy_events
            && matches!(
                dag["strategy"]["decision"]["op"].as_str(),
                Some("on_close@1" | "on_either@1")
            )
        {
            return Err(Failure::at(
                "strategy",
                "unsupported_capability",
                "Use a Gateway with strategy-events@1.",
            )
            .with(json!({"port":"strategy-events@1"})));
        }
        let decision = &dag["strategy"]["decision"];
        if !self.strategy_reactions
            && (decision.get("reset_on_expiry").is_some() || contains_term(decision, "is_fill"))
        {
            return Err(Failure::at(
                "strategy",
                "unsupported_capability",
                "Use a Gateway with strategy-reactions@1.",
            )
            .with(json!({"port":"strategy-reactions@1"})));
        }
        if !self.operations && (decision["op"] == "handle@1" || contains_term(decision, "op")) {
            self.require_operations()?;
        }
        Ok(())
    }
    pub async fn submit_wire(&self, id: &Id, dag: &Value, world: &str) -> Result<Run> {
        self.check_strategy(dag)?;
        let study = forecast::is_study(&dag["kind"]);
        let market = dag["kind"] == "receive";
        if market && !self.market {
            return Err(Failure::at(
                "market",
                "unsupported_capability",
                "Use a Gateway with market-receive@1.",
            ));
        }
        if study && !self.forecast {
            return Err(Failure::at(
                "forecast",
                "unsupported_capability",
                "Select a Gateway with forecast@1.",
            ));
        }
        if dag["kind"] == "campaign" && !self.campaign {
            return Err(Failure::at(
                "campaign",
                "unsupported_capability",
                "Select a campaign-enabled Gateway.",
            ));
        }
        if world == "paper" && !self.paper {
            return Err(Failure::at(
                "strategy",
                "unsupported_capability",
                "Use a recording-enabled Gateway.",
            ));
        }
        let value = self
            .message(&json!({"op":"submit","world":world,"request_id":id.as_str(),"dag":dag}))
            .await?;
        if value["receipt"]["world"] != world
            || market != (value["receipt"]["action"] == "receive")
            || (market && !market::matches(dag, &value["receipt"]))
            || ((world == "paper" || study || forecast::is_study(&value["receipt"]["action"]))
                && value["receipt"]["action"] != dag["kind"])
            || (study && value["receipt"]["plan"]["input"] != forecast::digest(dag))
        {
            return Err(Failure::broken());
        }
        Run::parse(value, Reference::Request(id), self.project(), false)
    }
    pub async fn lookup(&self, by: Reference<'_>) -> Result<Run> {
        Run::parse(
            self.message(&by.wire("lookup")).await?,
            by,
            self.project(),
            true,
        )
    }
    pub async fn trace(&self, by: Reference<'_>) -> Result<Run> {
        self.read_trace(by, None).await
    }

    /// Use the next cursor from progress.trace.page to continue the same snapshot.
    pub async fn market_history(
        &self,
        by: Reference<'_>,
        symbol: &str,
        limit: u16,
        cursor: Option<&Value>,
    ) -> Result<Run> {
        if !self.market {
            return Err(Failure::at(
                "market",
                "unsupported_capability",
                "Use a Gateway with market-receive@1.",
            ));
        }
        self.read_trace(by, Some(market::history_query(symbol, limit, cursor)?))
            .await
    }

    async fn read_trace(&self, by: Reference<'_>, page: Option<Value>) -> Result<Run> {
        let mut request = by.wire("trace");
        if let Some(p) = page {
            request["page"] = p;
        }
        let reply = self.message(&request).await?;
        if reply["receipt"]["action"] == "receive" {
            if !market::valid_trace(&reply, request.get("page")) {
                return Err(Failure::broken());
            }
        } else if request.get("page").is_some() {
            return Err(Failure::broken());
        }
        if forecast::is_study(&reply["receipt"]["action"])
            && reply["progress"]["complete"] == true
            && reply["progress"].get("trace").is_none()
        {
            return Err(Failure::broken());
        }
        Run::parse(reply, by, self.project(), true)
    }
    pub async fn resume(&self, by: Reference<'_>) -> Result<Run> {
        Run::parse(
            self.message(&by.wire("resume")).await?,
            by,
            self.project(),
            false,
        )
    }
    pub async fn wait(&self, id: &Id, timeout: Duration) -> Result<Run> {
        let start = tokio::time::Instant::now();
        loop {
            let state = self.lookup(Reference::Request(id)).await?;
            let pending = matches!(&state.state, State::Following | State::Publishing)
                || matches!(&state.state,State::Held(reason) if matches!(reason.as_str(),"waiting_history"|"waiting_input"));
            if !pending || start.elapsed() >= timeout {
                return Ok(state);
            }
            tokio::time::sleep(Duration::from_millis(25)).await;
        }
    }
    pub async fn close(mut self) -> Result<()> {
        if let Some(owner) = self.owner.take() {
            spawn_blocking(move || owner.finish())
                .await
                .map_err(|_| Failure::startup())??;
        }
        Ok(())
    }
}

pub struct Session {
    client: AsyncSession,
    runtime: Runtime,
}

impl Session {
    fn runtime() -> Result<Runtime> {
        if tokio::runtime::Handle::try_current().is_ok() {
            return Err(Failure::at(
                "session",
                "async_required",
                "Use AsyncSession inside a Tokio runtime.",
            ));
        }
        Builder::new_current_thread()
            .enable_all()
            .build()
            .map_err(|_| Failure::startup())
    }
    pub fn local(root: impl AsRef<Path>, feed: Feed) -> Result<Self> {
        Self::local_configured(root, feed, None)
    }
    pub fn local_configured(
        root: impl AsRef<Path>,
        feed: Feed,
        control: Option<std::path::PathBuf>,
    ) -> Result<Self> {
        let runtime = Self::runtime()?;
        let client = runtime.block_on(AsyncSession::local_configured(root, feed, control))?;
        Ok(Self { client, runtime })
    }
    pub fn connect(profile: impl AsRef<Path>) -> Result<Self> {
        let runtime = Self::runtime()?;
        let client = runtime.block_on(AsyncSession::connect(profile))?;
        Ok(Self { client, runtime })
    }
    pub fn mode(&self) -> Mode {
        self.client.mode()
    }
    pub fn project(&self) -> &str {
        self.client.project()
    }
    pub fn ready(&self) -> Result<Value> {
        self.runtime.block_on(self.client.ready())
    }
    pub fn submit(&self, id: &Id, dag: &Dag) -> Result<Run> {
        self.runtime.block_on(self.client.submit(id, dag))
    }
    pub fn study(&self, id: &Id, study: &Study) -> Result<Run> {
        self.runtime.block_on(self.client.study(id, study))
    }
    pub fn run_strategy(&self, id: &Id, trial: &Trial) -> Result<Run> {
        self.runtime.block_on(self.client.run_strategy(id, trial))
    }
    pub fn register_market(&self, id: &Id, market: &Market) -> Result<Run> {
        self.runtime
            .block_on(self.client.register_market(id, market))
    }
    pub fn unsubscribe(&self, by: Reference<'_>) -> Result<Run> {
        self.runtime.block_on(self.client.unsubscribe(by))
    }
    pub fn submit_campaign(&self, id: &Id, campaign: &Campaign) -> Result<Run> {
        self.runtime
            .block_on(self.client.submit_campaign(id, campaign))
    }
    pub fn withdraw(&self, id: &Id, run: &Id) -> Result<Run> {
        self.runtime.block_on(self.client.withdraw(id, run))
    }
    pub fn lookup(&self, by: Reference<'_>) -> Result<Run> {
        self.runtime.block_on(self.client.lookup(by))
    }
    pub fn market_history(
        &self,
        by: Reference<'_>,
        symbol: &str,
        limit: u16,
        cursor: Option<&Value>,
    ) -> Result<Run> {
        self.runtime
            .block_on(self.client.market_history(by, symbol, limit, cursor))
    }

    pub fn trace(&self, by: Reference<'_>) -> Result<Run> {
        self.runtime.block_on(self.client.trace(by))
    }
    pub fn resume(&self, by: Reference<'_>) -> Result<Run> {
        self.runtime.block_on(self.client.resume(by))
    }
    pub fn wait(&self, id: &Id, timeout: Duration) -> Result<Run> {
        self.runtime.block_on(self.client.wait(id, timeout))
    }
    pub fn close(self) -> Result<()> {
        self.runtime.block_on(self.client.close())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn bind_run_and_current_grant() {
        let good = json!({"receipt":{"accepted":true,"world":"research","project":"p","request_id":"q","run":"r","action":"analyze"},
            "grant":{"read":true,"version":2,"trade":false,"world":"research","domain":"research_data","action":"lookup"},
            "progress":{"complete":true,"state":"complete"}});
        let id = Id::parse("r").unwrap();
        let accept = |v| Run::parse(v, Reference::Run(&id), "p", true);
        assert!(accept(good.clone()).is_ok());
        for (group, key, value) in [
            ("receipt", "project", json!("other")),
            ("receipt", "run", json!("other")),
            ("grant", "domain", json!("other")),
            ("grant", "trade", json!(true)),
            ("grant", "read", json!(false)),
            ("grant", "version", json!(false)),
            ("grant", "action", json!("analyze")),
            ("progress", "state", json!("gap")),
        ] {
            let mut wrong = good.clone();
            wrong[group][key] = value;
            assert!(accept(wrong).is_err());
        }
    }
    #[cfg(unix)]
    #[tokio::test(flavor = "current_thread")]
    async fn implicit_shutdown_never_waits_for_the_supervisor_on_the_caller() {
        use std::os::fd::OwnedFd;
        use std::os::unix::net::UnixStream;
        use std::sync::mpsc;
        // The mock supervisor will not exit until another task gets to run.
        // Only the watchdog may break a deadlock. No threshold on runtime speed.
        for failed_start in [false, true] {
            let (release, pipe) = UnixStream::pair().unwrap();
            let child = Command::new("cat")
                .stdin(Stdio::from(OwnedFd::from(pipe)))
                .stdout(Stdio::null())
                .spawn()
                .unwrap();
            let owner = Owner(Some(child));
            let (sent, progressed) = mpsc::channel();
            let watch = std::thread::spawn(move || {
                let observed = progressed.recv_timeout(Duration::from_secs(3)).is_ok();
                drop(release);
                observed
            });
            if failed_start {
                let target = Profile {
                    project: "project".into(),
                    gateway: "invalid".into(),
                    token: "test".into(),
                    mode: Mode::PseudoDistributed,
                    requires: vec![],
                    ca_pem: None,
                };
                assert!(
                    AsyncSession::open(
                        target,
                        Mode::PseudoDistributed,
                        Some(owner),
                        Default::default()
                    )
                    .await
                    .is_err()
                );
            } else {
                drop(owner);
            }
            tokio::spawn(async move {
                let _ = sent.send(());
            })
            .await
            .unwrap();
            assert!(
                watch.join().unwrap(),
                "the executor stalled during owner cleanup"
            );
        }
    }
}
