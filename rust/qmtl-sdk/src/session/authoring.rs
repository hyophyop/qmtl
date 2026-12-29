//! World-local execution handles for finite recordings. Inspecting a run has no write path.
use super::{AsyncSession, Failure, Id, Reference, Result, Run, RunReference, Session, references};
use crate::{
    Backfill, Campaign, Execution, Load, Operation, Placement, Recording, Registry, Strategy,
    Trial, forecast::digest, strategy::campaign::review_fields,
};
use serde_json::{Value, json};
use std::time::Duration;
use tokio::{task::spawn_blocking, time::Instant};

mod wait;

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DataRef {
    name: Id,
    revision: u64,
}

impl DataRef {
    pub fn new(name: &str, revision: u64) -> Result<Self> {
        if revision == 0 || revision > i64::MAX as u64 {
            return Err(Failure::invalid());
        }
        Ok(Self {
            name: Id::parse(name)?,
            revision,
        })
    }
}
impl std::fmt::Display for DataRef {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}@{}", self.name.as_str(), self.revision)
    }
}

#[derive(Debug, Clone, Copy)]
pub enum Data<'a> {
    Default,
    Named(&'a str),
    Pinned(&'a DataRef),
    Recorded(&'a Recording),
}
impl<'a> From<&'a str> for Data<'a> {
    fn from(s: &'a str) -> Self {
        Self::Named(s)
    }
}
impl<'a> From<&'a DataRef> for Data<'a> {
    fn from(r: &'a DataRef) -> Self {
        Self::Pinned(r)
    }
}
impl<'a> From<&'a Recording> for Data<'a> {
    fn from(r: &'a Recording) -> Self {
        Self::Recorded(r)
    }
}

impl Data<'_> {
    fn wire(self) -> Result<Value> {
        match self {
            Self::Default => Ok(Value::Null),
            Self::Pinned(r) => Ok(json!(r.to_string())),
            Self::Recorded(r) => Ok(r.wire()),
            Self::Named(s) => {
                if let Some((name, rev)) = s.split_once('@') {
                    let data = DataRef::new(name, rev.parse().map_err(|_| Failure::invalid())?)?;
                    if data.to_string() != s {
                        return Err(Failure::invalid());
                    }
                } else {
                    Id::parse(s)?;
                }
                Ok(json!(s))
            }
        }
    }
}

impl Strategy {
    pub fn explain(&self) -> Value {
        let strategy = self.wire();
        let history = self.history();
        let requirements = super::strategy_features::explain(&strategy);
        let mut details = json!({
            "history":history, "triggers":strategy["triggers"], "required_features":requirements,
            "world":null, "build":null, "placement":null, "trade":false,
        });
        details["strategy"] = strategy;
        details
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Stage {
    Accepted,
    Committed,
    Propagated,
    Reconciled,
}

impl Stage {
    fn from_wire(s: &Value) -> Option<Self> {
        Self::parse(s.as_str()?)
    }

    pub(super) fn parse(s: &str) -> Option<Self> {
        match s {
            "accepted" => Some(Self::Accepted),
            "committed" => Some(Self::Committed),
            "propagated" => Some(Self::Propagated),
            "reconciled" => Some(Self::Reconciled),
            _ => None,
        }
    }
}

pub struct World<'a, S = Session> {
    session: &'a S,
}
pub struct Submission<'a, S = Session> {
    session: &'a S,
    draft: Result<Draft>,
}
pub struct Plan<'a, S = Session> {
    session: &'a S,
    prepared: Prepared,
}
pub struct WorldRun<'a, S = Session> {
    session: &'a S,
    observed: Run,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Choice {
    Default,
    Action,
    Preset,
}

enum Refresh {
    Lookup,
    Trace,
    Resume,
}

struct Draft {
    id: Id,
    automatic: bool,
    dag: Value,
    choice: Choice,
}
struct Prepared {
    draft: Draft,
    details: Value,
}

fn conflict() -> Failure {
    Failure::at(
        "request",
        "conflicting_options",
        "Choose one action, source and placement.",
    )
}

impl Draft {
    fn fresh(dag: Value, choice: Choice) -> Result<Self> {
        Ok(Self {
            id: references::generate()?,
            automatic: true,
            dag,
            choice,
        })
    }
    fn legacy(mut dag: Value) -> Result<Self> {
        let recording = dag
            .as_object_mut()
            .and_then(|m| m.remove("recording"))
            .ok_or_else(Failure::invalid)?;
        dag["source"] = recording;
        Self::fresh(dag, Choice::Preset)
    }
    fn option(&mut self, name: &str, value: Value, default: bool) -> Result<()> {
        if !default && self.dag[name] != value {
            return Err(conflict());
        }
        self.dag[name] = value;
        Ok(())
    }
    fn action(&mut self, kind: &str) -> Result<()> {
        self.option("kind", json!(kind), self.choice == Choice::Default)?;
        if self.choice == Choice::Default {
            self.choice = Choice::Action;
        }
        Ok(())
    }
}

impl<'a, S> World<'a, S> {
    fn wrap(&self, draft: Result<Draft>) -> Result<Submission<'a, S>> {
        let draft = draft?;
        Ok(Submission {
            session: self.session,
            draft: Ok(draft),
        })
    }
    pub fn request<'d>(
        &self,
        strategy: &Strategy,
        data: impl Into<Data<'d>>,
    ) -> Result<Submission<'a, S>> {
        let dag = json!({"kind":"evaluate","placement":"auto","artifact":"current","latency":"exploratory","strategy":strategy.wire(),"source":data.into().wire()?});
        self.wrap(Draft::fresh(dag, Choice::Default))
    }
    pub fn trial(&self, trial: &Trial) -> Result<Submission<'a, S>> {
        self.wrap(Draft::legacy(trial.wire()))
    }
    pub fn review(&self, campaign: &Campaign) -> Result<Submission<'a, S>> {
        self.wrap(Draft::legacy(campaign.wire()))
    }
}

impl<S> Submission<'_, S> {
    fn change(mut self, mutate: impl FnOnce(&mut Draft) -> Result<()>) -> Self {
        self.draft = self.draft.and_then(|mut d| {
            mutate(&mut d)?;
            Ok(d)
        });
        self
    }
    pub fn request_id(self, key: Id) -> Self {
        self.change(|d| {
            if !d.automatic && d.id != key {
                return Err(conflict());
            }
            d.id = key;
            d.automatic = false;
            Ok(())
        })
    }
    pub fn id(&self) -> Result<&Id> {
        self.draft.as_ref().map(|d| &d.id).map_err(Clone::clone)
    }
    pub fn simulate(self) -> Self {
        self.change(|d| d.action("simulate"))
    }
    pub fn evaluate(self) -> Self {
        self.change(|d| d.action("evaluate"))
    }
    pub fn campaign(self, account: Id, slot: Id) -> Self {
        self.review(
            account,
            slot,
            Backfill::default(),
            Execution::Paper,
            Load::default(),
        )
    }
    pub fn review(
        self,
        account: Id,
        slot: Id,
        backfill: Backfill,
        execution: Execution,
        load: Load,
    ) -> Self {
        self.change(|d| {
            if matches!(slot.as_str(), "common" | "unassigned") {
                return Err(Failure::at(
                    "slot",
                    "invalid_scope",
                    "Choose a strategy slot.",
                ));
            }
            let prior = (d.dag["kind"] == "campaign").then(|| d.dag.clone());
            d.action("campaign")?;
            let required = d.dag["latency"] == "required";
            review_fields(&mut d.dag, &account, &slot, &backfill, execution, load);
            if prior.is_some_and(|previous| previous != d.dag)
                || (required && d.dag["latency"] != "required")
            {
                return Err(conflict());
            }
            Ok(())
        })
    }
    pub fn placement(self, placement: Placement) -> Self {
        self.change(|d| {
            d.option(
                "placement",
                json!(placement.name()),
                d.dag["placement"] == "auto",
            )
        })
    }
    pub fn bind(self, artifact: Id) -> Self {
        self.change(|d| {
            d.option(
                "artifact",
                json!(artifact.as_str()),
                d.dag["artifact"] == "current",
            )
        })
    }
    pub fn require_latency(self) -> Self {
        self.change(|d| {
            d.option(
                "latency",
                json!("required"),
                d.choice != Choice::Preset && d.dag["kind"] != "campaign",
            )
        })
    }
}
impl<S> Plan<'_, S> {
    pub fn details(&self) -> &Value {
        &self.prepared.details
    }
    pub fn request_id(&self) -> &Id {
        &self.prepared.draft.id
    }
}
impl<'a, S> WorldRun<'a, S> {
    pub fn request_id(&self) -> &Id {
        &self.observed.request
    }
    pub fn run(&self) -> &Id {
        &self.observed.run
    }
    /// Save this reference to read just this run in another session or SDK.
    pub fn reference(&self) -> RunReference {
        RunReference::accepted(&self.observed)
    }
    pub fn receipt(&self) -> &Value {
        &self.observed.data["receipt"]
    }
    pub fn summary(&self) -> &Value {
        &self.observed.data["summary"]
    }
    fn withdrawal(&self, key: Option<Id>) -> Result<Submission<'a, S>> {
        if self.receipt()["action"] != "simulate" {
            return Err(Failure::at(
                "withdraw",
                "wrong_scope",
                "Only a recording simulation can be withdrawn.",
            ));
        }
        let d = Draft::fresh(
            json!({"kind":"withdraw","target":self.run().as_str()}),
            Choice::Preset,
        )?;
        let s = Submission {
            session: self.session,
            draft: Ok(d),
        };
        Ok(if let Some(id) = key {
            s.request_id(id)
        } else {
            s
        })
    }
}
fn placement(plan: &Value, binding: &Value) -> bool {
    if plan["kind"] == "withdraw" {
        return binding.get("requested") == Some(&Value::Null) && plan.get("placement").is_none();
    }
    match binding["requested"].as_str() {
        Some("auto" | "local") => plan["placement"] == "local",
        Some("worker") => plan["placement"] == "worker",
        _ => false,
    }
}

fn matches(dag: &Value, plan: &Value, binding: &Value) -> bool {
    if binding["requested"] != dag["placement"] || !placement(plan, binding) {
        return false;
    }
    if dag["kind"] == "withdraw" {
        return plan == dag;
    }
    let Some(fields) = dag.as_object() else {
        return false;
    };
    for (name, value) in fields {
        match name.as_str() {
            "strategy" | "source" | "placement" => (),
            "backfill" if plan[name] == digest(value) => (),
            _ if plan[name] == *value => (),
            _ => return false,
        }
    }
    fn sorted(strategy: &Value) -> Option<Value> {
        let mut normalized = strategy.clone();
        for field in ["ports", "triggers"] {
            normalized
                .get_mut(field)?
                .as_array_mut()?
                .sort_by_cached_key(|v| v.to_string());
        }
        Some(normalized)
    }
    if let Some(sent) = dag.get("strategy") {
        let actual = &plan["strategy"];
        if sent["ir"] == 3 && actual["ir"] == 2 {
            let Ok(maker) = Strategy::read(actual.to_string().as_bytes()) else {
                return false;
            };
            if maker
                .expand()
                .ok()
                .is_none_or(|program| program.wire() != *sent)
            {
                return false;
            }
        } else if sorted(sent).is_none_or(|s| Some(s) != sorted(actual)) {
            return false;
        }
    }
    match &dag["source"] {
        Value::Object(_) => binding["data"].is_null() && plan["input"] == digest(&dag["source"]),
        Value::Null => binding["default"] == true,
        Value::String(key) => binding["data"]
            .as_str()
            .is_some_and(|s| s == key || s.split_once('@').is_some_and(|(name, _)| name == key)),
        _ => false,
    }
}

fn graph(plan: &Value) -> String {
    digest(plan.get("strategy").unwrap_or(plan))
}

enum Expected<'a> {
    Prepared(&'a Value),
    Accepted(&'a Run),
    Recovery,
}

fn validate(run: Run, expected: Expected<'_>) -> Result<Run> {
    let receipt = &run.data["receipt"];
    let summary = &run.data["summary"];
    let progress = &run.data["progress"];
    if receipt["world"] != "paper" || !receipt["binding"].is_object() {
        return Err(Failure::at(
            "world",
            "wrong_scope",
            "Select a world submission.",
        ));
    }
    let matches = match expected {
        Expected::Accepted(original) => &original.data["receipt"] == receipt,
        Expected::Prepared(plan) => ["plan", "graph", "binding"]
            .iter()
            .all(|&key| plan[key] == receipt[key]),
        Expected::Recovery => {
            placement(&receipt["plan"], &receipt["binding"])
                && receipt["graph"] == graph(&receipt["plan"])
        }
    };
    if !matches
        || receipt["action"] != receipt["plan"]["kind"]
        || ["world", "run", "request_id", "action"]
            .iter()
            .any(|&k| summary[k] != receipt[k])
        || ["state", "stage", "complete"]
            .iter()
            .any(|&k| summary[k] != progress[k])
        || summary["data"] != receipt["binding"]["data"]
        || !super::run_progress::evidence_matches(&receipt["action"], progress, summary)
        || !super::first_result::consistent(summary, progress)
        || !super::recording_summary::consistent(progress, summary)
        || summary.get("requested") != Some(&receipt["binding"]["requested"])
        || summary.get("placement") != Some(&receipt["plan"]["placement"])
        || summary["live"] != false
        || summary.get("measured_pnl") != Some(&Value::Null)
    {
        return Err(Failure::broken());
    }
    Ok(run)
}
fn with_key(mut error: Failure, id: &Id) -> Failure {
    if error.error == "outcome_unknown" {
        error = error.with(json!({"request_id":id.as_str()}))
    }
    error
}

impl AsyncSession {
    fn check_world(&self, name: &str) -> Result<()> {
        if name != "paper" {
            return Err(Failure::at(
                "world",
                "unknown_world",
                "Choose the paper world.",
            ));
        }
        if !(self.authoring && self.paper) {
            return Err(Failure::at(
                "authoring",
                "unsupported_capability",
                "Use a recording world with authoring@1.",
            ));
        }
        Ok(())
    }
    pub fn world(&self, name: &str) -> Result<World<'_, Self>> {
        self.check_world(name)?;
        Ok(World { session: self })
    }

    async fn register_recipe(&self, op: Operation) -> Result<Value> {
        self.strategies.registration(&op)?;
        let reply = self
            .message(&json!({"op":"register_operation","world":"paper","package":op.package()}))
            .await?;
        if reply != op.binding() {
            return Err(Failure::broken());
        }
        Ok(reply)
    }
    async fn operation_registry(&self) -> Result<Registry> {
        self.strategies.require_operations()?;
        let reply = self
            .message(&json!({"op":"operations","world":"paper"}))
            .await?;
        Registry::read(&reply)
    }
    async fn reference_scope(&self) -> Result<String> {
        let reply = self
            .message(&json!({"op":"references","world":"paper"}))
            .await?;
        Ok(references::digest(&reply["scope"])?.to_owned())
    }

    async fn list_references(&self) -> Result<Vec<Id>> {
        let scope = self.reference_scope().await?;
        let root = self.references.clone();
        let project = self.project().to_owned();
        spawn_blocking(move || references::requests(&root, &project, &scope))
            .await
            .map_err(|_| Failure::broken())?
    }
    async fn inspect(&self, draft: Draft) -> Result<Prepared> {
        if draft.dag["kind"] == "campaign" && !self.campaign {
            return Err(Failure::at(
                "campaign",
                "unsupported_capability",
                "Select a campaign-enabled Gateway.",
            ));
        }
        self.strategies.check(&draft.dag["strategy"])?;
        let details=self.message(&json!({"op":"explain","world":"paper","dag":draft.dag,"request_id":draft.id.as_str()})).await?;
        crate::strategy::composition::operations::verify_bindings(&details["plan"])?;
        let scope = references::digest(&details["scope"])?;
        references::digest(&details["confirmation"])?;
        references::digest(&details["graph"])?;
        if details["world"] != "paper"
            || details["project"] != self.project()
            || details["action"] != draft.dag["kind"]
            || details["plan"]["kind"] != draft.dag["kind"]
            || !matches(&draft.dag, &details["plan"], &details["binding"])
            || details["graph"] != graph(&details["plan"])
            || !details["build"].as_str().is_some_and(super::identifier)
            || details["identity"] != references::identity(scope, &details)
            || details["read_version"].as_u64().is_none_or(|n| n == 0)
            || details["trade"] != false
        {
            return Err(Failure::broken());
        }
        Ok(Prepared { draft, details })
    }
    async fn send_prepared(&self, prepared: Prepared) -> Result<Run> {
        let Prepared { draft, details } = prepared;
        let root = self.references.clone();
        let project = self.project().to_owned();
        let (draft, details) = spawn_blocking(move || {
            let row = json!({
                "schema":1, "world":"paper", "project":project, "scope":details["scope"],
                "request_id":draft.id.as_str(), "identity":details["identity"],
                "confirmation":details["confirmation"], "dag":draft.dag, "plan":details["plan"],
                "binding":details["binding"], "read_version":details["read_version"],
                "build":details["build"]
            });
            references::keep(&root, &row, draft.automatic)?;
            Ok::<_, Failure>((draft, details))
        })
        .await
        .map_err(|_| Failure::broken())??;
        let id = &draft.id;
        let body = json!({"op":"submit","world":"paper","dag":draft.dag,"request_id":id.as_str(),"confirmation":details["confirmation"]});
        let reply = self.message(&body).await.map_err(|err| with_key(err, id))?;
        let run = Run::parse(reply, Reference::Request(id), self.project(), false)?;
        validate(run, Expected::Prepared(&details))
    }
    async fn refresh(&self, original: &Run, op: Refresh) -> Result<Run> {
        let key = Reference::Run(&original.run);
        let run = match op {
            Refresh::Lookup => self.lookup(key).await?,
            Refresh::Trace => self.trace(key).await?,
            Refresh::Resume => self
                .resume(key)
                .await
                .map_err(|err| with_key(err, &original.request))?,
        };
        validate(run, Expected::Accepted(original))
    }

    async fn reopen(&self, key: &RunReference) -> Result<Run> {
        let run = self.lookup(Reference::Run(key.run())).await?;
        key.checked(validate(run, Expected::Recovery)?)
    }

    async fn recover(&self, id: &Id) -> Result<Run> {
        let run = self.lookup(Reference::Request(id)).await?;
        let run = validate(run, Expected::Recovery)?;
        let scope = match run.data.get("reference_scope") {
            Some(value) => references::digest(value)?.to_owned(),
            None => self.reference_scope().await?,
        };
        let root = self.references.clone();
        let project = self.project().to_owned();
        spawn_blocking(move || {
            references::verify(&root, &project, &scope, &run.request, &run.data["receipt"])?;
            Ok(run)
        })
        .await
        .map_err(|_| Failure::broken())?
    }

    async fn wait_for_run(
        &self,
        original: &Run,
        stage: Option<Stage>,
        timeout: Duration,
    ) -> Result<Run> {
        wait::Wait::new(original, stage, timeout, Instant::now())?
            .observe(self)
            .await
    }
}

impl Session {
    pub fn world(&self, name: &str) -> Result<World<'_, Self>> {
        self.client.check_world(name)?;
        Ok(World { session: self })
    }
}

impl<'a> World<'a, AsyncSession> {
    pub async fn submit<'d>(
        &self,
        strategy: &Strategy,
        data: impl Into<Data<'d>>,
    ) -> Result<WorldRun<'a, AsyncSession>> {
        self.request(strategy, data)?.submit().await
    }
    pub async fn register(&self, op: impl Into<Operation>) -> Result<Value> {
        self.session.register_recipe(op.into()).await
    }
    pub async fn registry(&self) -> Result<Registry> {
        self.session.operation_registry().await
    }
    pub async fn requests(&self) -> Result<Vec<Id>> {
        self.session.list_references().await
    }
    /// Check the current grant and original receipt without advancing the run.
    pub async fn reopen(&self, key: &RunReference) -> Result<WorldRun<'a, AsyncSession>> {
        Ok(WorldRun {
            session: self.session,
            observed: self.session.reopen(key).await?,
        })
    }
    pub async fn lookup(&self, id: &Id) -> Result<WorldRun<'a, AsyncSession>> {
        Ok(WorldRun {
            session: self.session,
            observed: self.session.recover(id).await?,
        })
    }
}
impl<'a> Submission<'a, AsyncSession> {
    pub async fn explain(self) -> Result<Plan<'a, AsyncSession>> {
        Ok(Plan {
            session: self.session,
            prepared: self.session.inspect(self.draft?).await?,
        })
    }
    pub async fn submit(self) -> Result<WorldRun<'a, AsyncSession>> {
        self.explain().await?.submit().await
    }
}
impl<'a> Plan<'a, AsyncSession> {
    pub async fn submit(self) -> Result<WorldRun<'a, AsyncSession>> {
        Ok(WorldRun {
            session: self.session,
            observed: self.session.send_prepared(self.prepared).await?,
        })
    }
}
impl<'a> WorldRun<'a, AsyncSession> {
    async fn refresh(&self, op: Refresh) -> Result<Run> {
        self.session.refresh(&self.observed, op).await
    }
    pub async fn status(&self) -> Result<Value> {
        Ok(self.refresh(Refresh::Lookup).await?.data["summary"].take())
    }
    pub async fn result(&self) -> Result<Value> {
        Ok(self.refresh(Refresh::Lookup).await?.data["progress"].take())
    }
    pub async fn trace(&self) -> Result<Value> {
        Ok(self.refresh(Refresh::Trace).await?.data["progress"].take())
    }
    /// Find first differences on the aligned prefix without advancing either run.
    pub async fn compare(&self, other: &Self) -> Result<Value> {
        if !std::ptr::eq(self.session, other.session) {
            return Err(super::comparison::scope());
        }
        self.session
            .comparison(self.receipt(), other.receipt())
            .await
    }
    pub async fn wait(&self) -> Result<Self> {
        self.wait_until(None, Duration::from_secs(10)).await
    }
    /// Count lookup and validation within the deadline. A zero duration samples once.
    pub async fn wait_until(&self, stage: Option<Stage>, timeout: Duration) -> Result<Self> {
        Ok(WorldRun {
            session: self.session,
            observed: self
                .session
                .wait_for_run(&self.observed, stage, timeout)
                .await?,
        })
    }
    pub async fn resume(&self) -> Result<Self> {
        Ok(WorldRun {
            session: self.session,
            observed: self.refresh(Refresh::Resume).await?,
        })
    }
    pub async fn withdraw(&self) -> Result<Self> {
        self.withdraw_with_id(None).await
    }
    pub async fn withdraw_with_id(&self, id: Option<Id>) -> Result<Self> {
        self.withdrawal(id)?.submit().await
    }
}

impl<'a> World<'a, Session> {
    pub fn submit<'d>(
        &self,
        strategy: &Strategy,
        data: impl Into<Data<'d>>,
    ) -> Result<WorldRun<'a, Session>> {
        self.request(strategy, data)?.submit()
    }
    pub fn register(&self, op: impl Into<Operation>) -> Result<Value> {
        self.session
            .runtime
            .block_on(self.session.client.register_recipe(op.into()))
    }
    pub fn registry(&self) -> Result<Registry> {
        self.session
            .runtime
            .block_on(self.session.client.operation_registry())
    }
    pub fn requests(&self) -> Result<Vec<Id>> {
        self.session
            .runtime
            .block_on(self.session.client.list_references())
    }
    /// Check the current grant and original receipt without advancing the run.
    pub fn reopen(&self, key: &RunReference) -> Result<WorldRun<'a, Session>> {
        Ok(WorldRun {
            session: self.session,
            observed: self
                .session
                .runtime
                .block_on(self.session.client.reopen(key))?,
        })
    }
    pub fn lookup(&self, id: &Id) -> Result<WorldRun<'a, Session>> {
        Ok(WorldRun {
            session: self.session,
            observed: self
                .session
                .runtime
                .block_on(self.session.client.recover(id))?,
        })
    }
}
impl<'a> Submission<'a, Session> {
    pub fn explain(self) -> Result<Plan<'a, Session>> {
        Ok(Plan {
            session: self.session,
            prepared: self
                .session
                .runtime
                .block_on(self.session.client.inspect(self.draft?))?,
        })
    }
    pub fn submit(self) -> Result<WorldRun<'a, Session>> {
        self.explain()?.submit()
    }
}
impl<'a> Plan<'a, Session> {
    pub fn submit(self) -> Result<WorldRun<'a, Session>> {
        Ok(WorldRun {
            session: self.session,
            observed: self
                .session
                .runtime
                .block_on(self.session.client.send_prepared(self.prepared))?,
        })
    }
}
impl<'a> WorldRun<'a, Session> {
    fn refresh(&self, op: Refresh) -> Result<Run> {
        self.session
            .runtime
            .block_on(self.session.client.refresh(&self.observed, op))
    }
    pub fn status(&self) -> Result<Value> {
        Ok(self.refresh(Refresh::Lookup)?.data["summary"].take())
    }
    pub fn result(&self) -> Result<Value> {
        Ok(self.refresh(Refresh::Lookup)?.data["progress"].take())
    }
    pub fn trace(&self) -> Result<Value> {
        Ok(self.refresh(Refresh::Trace)?.data["progress"].take())
    }
    /// Find first differences on the aligned prefix without advancing either run.
    pub fn compare(&self, other: &Self) -> Result<Value> {
        if !std::ptr::eq(self.session, other.session) {
            return Err(super::comparison::scope());
        }
        self.session.runtime.block_on(
            self.session
                .client
                .comparison(self.receipt(), other.receipt()),
        )
    }
    pub fn wait(&self) -> Result<Self> {
        self.wait_until(None, Duration::from_secs(10))
    }
    /// Count lookup and validation within the deadline. A zero duration samples once.
    pub fn wait_until(&self, stage: Option<Stage>, timeout: Duration) -> Result<Self> {
        Ok(WorldRun {
            session: self.session,
            observed: self
                .session
                .runtime
                .block_on(
                    self.session
                        .client
                        .wait_for_run(&self.observed, stage, timeout),
                )?,
        })
    }
    pub fn resume(&self) -> Result<Self> {
        Ok(WorldRun {
            session: self.session,
            observed: self.refresh(Refresh::Resume)?,
        })
    }
    pub fn withdraw(&self) -> Result<Self> {
        self.withdraw_with_id(None)
    }
    pub fn withdraw_with_id(&self, id: Option<Id>) -> Result<Self> {
        self.withdrawal(id)?.submit()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::TrialKind;

    fn world() -> World<'static, ()> {
        World { session: &() }
    }
    fn maker() -> Strategy {
        Strategy::quotes("X", 5, 12, 2, 1, None).unwrap()
    }

    #[test]
    fn options_check_conflicts_before_contacting_the_gateway() {
        let world = world();
        let request = || world.request(&maker(), "day1").unwrap();
        let expected = request().draft.unwrap().dag;
        assert_eq!(expected["kind"], "evaluate");
        assert_eq!(expected["source"], "day1");
        let id = || Id::parse("mine").unwrap();
        let other = || Id::parse("other").unwrap();
        let chosen = request()
            .request_id(id())
            .simulate()
            .placement(Placement::Worker);
        assert_eq!(chosen.id().unwrap(), &id());
        assert_eq!(chosen.draft.unwrap().dag["placement"], "worker");
        for conflict in [
            request().simulate().evaluate(),
            request().bind(id()).bind(other()),
            request().request_id(id()).request_id(other()),
            request()
                .placement(Placement::Worker)
                .placement(Placement::Local),
            request().campaign(id(), other()).simulate(),
            request().campaign(id(), other()).campaign(id(), id()),
        ] {
            assert_eq!(conflict.id().unwrap_err().error, "conflicting_options")
        }
    }

    #[test]
    fn a_trial_preserves_its_explicit_choices() {
        let world = world();
        let tape=Recording::read(br#"{"schema":1,"history":[],"events":[{}],"config":{"cut":0,"inventory":0,"capacity":2,"first_order":1,"max_age":20,"policy_end":50}}"#).unwrap();
        let t = Trial::new(maker(), tape, TrialKind::Simulate, Placement::Worker);
        let req = || world.trial(&t).unwrap();
        let draft = req().draft.unwrap();
        assert_eq!(draft.dag["kind"], "simulate");
        assert_eq!(draft.dag["source"], t.wire()["recording"]);
        for conflict in [
            req().evaluate(),
            req().placement(Placement::Local),
            req().require_latency(),
        ] {
            assert_eq!(conflict.id().unwrap_err().error, "conflicting_options")
        }
    }

    #[test]
    fn recovery_checks_the_request_against_the_selected_placement() {
        for requested in [
            json!("auto"),
            json!("local"),
            json!("worker"),
            json!(true),
            Value::Null,
        ] {
            for chosen in [json!("local"), json!("worker"), json!(true), Value::Null] {
                let expected = matches!(
                    (requested.as_str(), chosen.as_str()),
                    (Some("auto" | "local"), Some("local")) | (Some("worker"), Some("worker"))
                );
                let plan = json!({"kind":"evaluate", "placement":chosen});
                assert_eq!(placement(&plan, &json!({"requested":requested})), expected);
            }
        }
        let stop = json!({"kind":"withdraw"});
        assert!(placement(&stop, &json!({"requested":null})));
        assert!(!placement(&stop, &json!({})));
        assert!(!placement(&stop, &json!({"requested":"local"})));
    }

    #[test]
    fn canonical_references_pin_the_source() {
        for invalid in [
            "@",
            "a@",
            "a@1@1",
            "a@01",
            "a@+1",
            "a@0",
            "a@9223372036854775808",
        ] {
            assert!(world().request(&maker(), invalid).is_err())
        }
        let pinned = DataRef::new("a", 1).unwrap();
        let dag = world()
            .request(&maker(), &pinned)
            .unwrap()
            .draft
            .unwrap()
            .dag;
        let mut plan = dag.clone();
        plan["placement"] = json!("local");
        let binding = json!({"requested":"auto","data":"a@1","default":false});
        assert!(matches(&dag, &plan, &binding));
        let mut moved = binding.clone();
        moved["data"] = json!("a@2");
        assert!(!matches(&dag, &plan, &moved));
        plan["strategy"]["decision"]["op"] = json!("another");
        assert!(!matches(&dag, &plan, &binding));
    }
}
