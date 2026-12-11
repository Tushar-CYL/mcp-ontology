# Strata — Product Direction, Status & Production Thinking

_Last updated: 2026-12-09_

This file has two parts:

1. **Part A** — the manager + teammate discussion, exactly as it was shared (verbatim).
2. **Part B** — a full end-to-end analysis: what is done, what is pending, and what
   production-level needs to look like, with straight recommendations.

---

# PART A — Discussion (verbatim, 12/9 20:00)

> Speakers: Speaker 1 = Manoj (manager), Speaker 2 = teammate (Prija/Vishal),
> Speaker 3 = Aryan. Captured as shared, unedited.

Speaker 1 00:00:00
new ontology or create new context whatever it is I'm going to create what is that create within create now I'm going to say I'm going to create ontology I'm going to create this I'm going to create that I'm just going to tell that then I'm going to select what is your data set okay you have an already available data base or data warehouse listed you can kind of pull the table what are tables okay and what is the max volume of table we can add that's a question mark you need to have a clarity on okay I can add 20 30 whatever it is you can.

Speaker 2 00:00:30
Yeah, I actually tested with 30.

Speaker 1 00:00:36
Okay, for now we are putting it as 25 max.

Speaker 1 00:00:38
Okay. And then I have some flat files, everything.

Speaker 1 00:00:41
I'm doing everything. This is setup, initial setup for creating that.

Speaker 1 00:00:45
If there is a new database to be onboarded, I can kind of put some new database name.

Speaker 1 00:00:49
So it will be also kind of configured so that you can kind of pull the data.

Speaker 1 00:00:52
So once it is done, so you are kind of provisioning, okay, next one is ontology.

Speaker 1 00:00:58
You want to go and do ontology, building ontology.

Speaker 1 00:01:00
Then we are processing the data, AI agents or AI ecosystem will run the process and process and kind of take the ontology layer.

Speaker 1 00:01:11
Okay, run it and kind of create an ontology layer.

Speaker 1 00:01:13
It's an AI powered ontology layer creating created.

Speaker 1 00:01:16
For that, we should have three components.

Speaker 1 00:01:18
Am I right? The knowledge base of the ontology, okay, has to be or not for everything.

Speaker 1 00:01:22
We have to have three dimensions.

Speaker 1 00:01:24
One is it should have a technical knowledge, how to do ontology, build ontology.

Speaker 1 00:01:28
It should have domain knowledge, how to build ontology.

Speaker 1 00:01:32
It should have, sorry, about the domain of ontology.

Speaker 1 00:01:34
It should have process knowledge of that particular domain or area, okay?

Speaker 1 00:01:40
Okay, that is something.

Speaker 1 00:01:41
If not, we should provision users to kind of add that also.

Speaker 1 00:01:45
That's the provision we are going to provide.

Speaker 1 00:01:47
Once it is done, everything is done.

Speaker 1 00:01:49
And then, for example, I'm creating it.

Speaker 1 00:01:51
So then I want to send it to my boss, Aryan.

Speaker 1 00:01:55
I'm sharing it with Aryan.

Speaker 1 00:01:56
Aryan, this is what I have created for this data set.

Speaker 1 00:01:59
Can you please review it and explore and review and certify it?

Speaker 1 00:02:03
Then he's reviewing it.

Speaker 1 00:02:05
He finds, okay, this is good.

Speaker 1 00:02:06
We can publish it. So then what is happening is this is being

Speaker 1 00:02:11
opened up the publish is nothing but I'm going to store it in a common place in a certified way similar to a data governance setup now I'm going to publish and run it so the publish and make it available for the consumers consumers what a agents if they want to kind of do so for example I'm saying this sales data or it is a finance data finance data for Chile

Speaker 1 00:02:33
sales data for this particular thing.

Speaker 1 00:02:35
Okay. So domain data agent teams or agent creation teams can come and they can easily kind of select to certified this layer and they can consume it.

Speaker 2 00:02:47
Yeah, that's correct.

Speaker 1 00:02:48
I need to have a clarity on that as well.

Speaker 1 00:02:49
Okay. Publishing what I meant is I'm going to click on publish.

Speaker 1 00:02:53
It's nothing but I'm going to kind of put it on a database.

Speaker 1 00:02:57
or wherever layer. Arin, this is what I'm saying.

Speaker 1 00:02:59
I'm not sure whether I'm going to store everything on my database or a lakehouse, whatever it is, I'm not sure.

Speaker 1 00:03:06
You need to tell me. Okay, the next point is I'm going to kind of publish in the sense I'm going to have a repository where I can see all my published ontology or everything that is called as published.

Speaker 1 00:03:17
Till then it will be in draft state.

Speaker 1 00:03:19
Arin, if you remember how the case was used to be in our mass and activation, everything in Kargill request creation, everything on that.

Speaker 1 00:03:27
Okay. So that request will be mentioned as published.

Speaker 2 00:03:31
Yeah. So without like after the certify, it should be published.

Speaker 1 00:03:38
Basically, if I'm kind of going to approve, certify and publish it.

Speaker 1 00:03:42
So once Aryan has created it, okay, Aryan will test it, then he'll kind of do one thing.

Speaker 1 00:03:47
Aryan, connect with Manik, not Manik or anyone, okay, just ping someone, maybe Anup or whom over, ask them to show a demo of rule repository.

Speaker 1 00:03:56
There is a solution called rule repository.

Speaker 1 00:03:58
How it is happening? You can just ask them to show.

Speaker 1 00:04:00
You will be able to understand better.

Speaker 1 00:04:02
Once the rule is created, it will go to the next level person for approval.

Speaker 1 00:04:07
Easy case. The same way you guys have to follow here.

Speaker 1 00:04:10
Once the rule is created, you're going to send it out for approval.

Speaker 1 00:04:16
The show is creating, it is going to RN for approval.

Speaker 1 00:04:18
RN is reviewing it and approving it, it will get published.

Speaker 1 00:04:21
RN is going to review, approval and publish.

Speaker 1 00:04:23
That's what he's going to do.

Speaker 3 00:04:31
Okay. If you look in our group, I've sent something.

Speaker 3 00:04:33
So let's say Rashad, we built the initial ontology in our platform.

Speaker 3 00:04:38
We have certain layers of approvals while building.

Speaker 3 00:04:41
Once that ontology layer is built, let's say the company or whatever our client has a technology in their, let's say they have Neo4j or GraphDB.

Speaker 3 00:04:51
We need to convert our ontology into a format that is compliant with GraphDB.

Speaker 3 00:04:57
And we go to that certification layer.

Speaker 3 00:04:58
Once the, you know, approvals, okay, say, check out that, you know, this ontology is correct, the data source is correct, it's certified, it moves to the GraphDB server.

Speaker 3 00:05:07
From there, we can have MCPs in place or something that would allow the AIGs within the organization to use it.

Speaker 3 00:05:13
We need to add an intermediately

Speaker 3 00:05:17
I don't know, platform to store these repositories so that they can actually use it instead of our platform doing it.

Speaker 3 00:05:23
That's what I think Manoj is trying to say here.

Speaker 3 00:05:27
So if you look in our group, I assigned, let's say ontology repository.

Speaker 3 00:05:31
For ontology, it could be GraphDB or Neo4j.

Speaker 3 00:05:34
Access layer will be the MCB part that we have already done.

Speaker 3 00:05:37
I am not sure if Neo4j or how GraphDB and Neo4j work, but we have to somehow mimic that access layer part in that platform now.

Speaker 3 00:05:45
So we build an ontology, but it is stored somewhere else, used somewhere else.

Speaker 3 00:05:52
Is my understanding right, Manoj?

Speaker 1 00:06:01
This is what I'm, I want a kind of clarity on here.

Speaker 1 00:06:04
Okay, so where we are going to publish this, is it a database or is it something else?

Speaker 1 00:06:08
You guys tell me. Take your time and tell me.

Speaker 1 00:06:13
Okay, I'm not saying anything.

Speaker 1 00:06:14
That's what even mind out was around that it is going to be Neo4j.

Speaker 1 00:06:17
Or something else. Okay, you guys tell me, so what it is going to be, how it is going to be.

Speaker 3 00:06:24
Okay, all right.

Speaker 3 00:06:44
But the initial thought is to move the storage part out of a platform, and that's the initial thought.

Speaker 1 00:07:03
Sorry, give me one minute.

Speaker 3 00:07:05
Okay.

Speaker 1 00:08:28
Okay, sorry. Yeah, please tell me.

Speaker 3 00:08:33
No, I was just saying that we just need to look for alternate platforms to host or store our ontology layers.

Speaker 3 00:08:41
That's the initial view, right?

Speaker 3 00:08:44
We just, we want to make that ontology but not store it.

Speaker 1 00:08:48
See, it's not about storing.

Speaker 1 00:08:50
Storing in the sense even within our platform also we have to store somewhere only.

Speaker 3 00:08:54
Yeah.

Speaker 1 00:08:56
Correct, right? We are not offering this cloud service.

Speaker 1 00:09:02
See, what I was meaning about kind of publishers, we are saying that in our current scenario, we are going to store it in some database or some cases.

Speaker 1 00:09:09
Am I right? For example, Neo4j or database or data lake.

Speaker 1 00:09:13
In the client side also, we are going to say, sir, you want to store it here, you store it here.

Speaker 1 00:09:17
I want to kind of be a wrapper player, which is going to help the team to build this.

Speaker 1 00:09:23
That's it. That's my USP of my solution.

Speaker 1 00:09:29
For now we have granted Neo4j, if you want to do it, it's a clarity we need to have.

Speaker 1 00:09:35
But as a concept we are going to publish in a sense, approve and publish in a sense, it will get kind of stored in the DB.

Speaker 3 00:09:45
Okay.

Speaker 3 00:10:11
Okay, go ahead Manujam.

Speaker 3 00:10:13
Can you try a few things out and reach out with the answer?

Speaker 3 00:10:16
What would be the best?

Speaker 1 00:10:17
Yeah. Cool then see, that's what we are kind of getting in shape here.

Speaker 1 00:10:22
Okay, so only we need to kind of embed this.

Speaker 1 00:10:24
And the insight section will explore what else we can do around the insight section.

Speaker 1 00:10:28
Okay, the insight chat with data, insight report creation.

Speaker 1 00:10:32
Okay, and decision flows, that is something we'll explore.

Speaker 3 00:10:36
Yeah.

Speaker 3 00:10:40
By the way, Preja, did you segregate that flow, the data layer and the application part?

Speaker 2 00:10:47
No, didn't.

Speaker 3 00:10:50
OK, so Manoj, today on that demo that you saw, do you feel that there is a need for a separate application flow and a separate data layer flow?

Speaker 3 00:11:03
When you go to my application.

Speaker 1 00:11:06
Application and data layer.

Speaker 1 00:11:07
I just gone through only data I think today, correct me.

Speaker 2 00:11:11
Yeah.

Speaker 3 00:11:12
Okay. So in that same navbar, there's chat with data option.

Speaker 3 00:11:16
And what, if you remember on Friday, what we discussed was two segregated into two flows.

Speaker 3 00:11:21
One will be the data layer user comes, focuses on data layer, onboards their data, builds whatever layer they want.

Speaker 3 00:11:28
And that's the end of their user journey.

Speaker 3 00:11:30
Second user is a business user who will come on the application flow.

Speaker 3 00:11:33
They will either have two, three options, chat with their data or build a decision app or use a decision app.

Speaker 3 00:11:38
And they will just load whatever ontologies are already present in that session.

Speaker 3 00:11:44
And they will just use it directly and chat with their data, build dashboards or whatever.

Speaker 3 00:11:49
And what we currently have is these two flows combined.

Speaker 3 00:11:53
Most of these AI tools or most of these new age tools have these flow combined only.

Speaker 3 00:11:57
So just wanted to again check with you if you want them to be, you know, two different different sections or a single flow is fine.

Speaker 1 00:12:12
Chat is needed in data also.

Speaker 1 00:12:15
Okay. But insight and what you call insight report generation, insight chat, and then decision flow has to be also a separate focus is what I see.

Speaker 1 00:12:31
Correct, ma'am.

Speaker 3 00:12:34
We already have a chatbot in every layer ontology semantic.

Speaker 3 00:12:37
And aside from that, we have- That is what I'm saying.

Speaker 1 00:12:39
That is good to have. That's okay.

Speaker 1 00:12:42
Okay. So let's have another view also, which is, I think we need to think differently or better for that insight section.

Speaker 1 00:12:50
Am I right? Because that's a consumption layer.

Speaker 1 00:12:54
Say I want to build a forecasting report or I want to kind of build maybe agentic flows.

Speaker 1 00:12:58
I'm just thinking one. I'm just circulating it.

Speaker 1 00:13:00
Okay. How we can build it.

Speaker 1 00:13:02
Okay. Insight, I don't want to be a static now.

Speaker 1 00:13:04
I want to kind of build an agent over there.

Speaker 1 00:13:06
Can we use some platforms, something like that?

Speaker 1 00:13:10
That's even I'm thinking of.

Speaker 1 00:13:11
You guys tell me what we can do.

Speaker 1 00:13:13
Can we provision some user to come and create an agent over there?

Speaker 3 00:13:23
I mean, that was the initial intention with building your own agents on top of these case.

Speaker 1 00:13:29
But can we provision it?

Speaker 1 00:13:30
Can we allow users to come and create their own agents, customize it, something like that?

Speaker 1 00:13:35
Is it possible?

Speaker 2 00:13:36
We can, yeah, it's possible.

Speaker 1 00:13:39
But what is the tech stack around it then?

Speaker 2 00:13:46
Same I guess as how we get creating the same agents.

Speaker 2 00:13:51
Like we are given to user to open so they can choose like they want to finance report some kind of things.

Speaker 2 00:13:59
They can choose a finance agent so like this.

Speaker 3 00:14:08
But again, it will be on our platform only, not a third party platform.

Speaker 1 00:14:12
Okay.

Speaker 1 00:14:18
Think through and let me know how you want to take it up.

Speaker 1 00:14:21
Yeah, sure.

Speaker 3 00:14:23
Okay.

Speaker 1 00:14:24
Okay. See, that is the ultimate goal.

Speaker 1 00:14:27
Correct.

Speaker 3 00:14:29
Yeah.

Speaker 1 00:14:30
What we can have is like users can come and we can say that we'll kind of create agents, but

Speaker 1 00:14:35
Why can't we think on this way, Aryan?

Speaker 1 00:14:38
So we have created ontology, everything.

Speaker 1 00:14:40
Great. Now I'm saying that within my insights section, we'll have multiple agents which I can kind of create it on my one separately.

Speaker 1 00:14:48
I can kind of publish it over there.

Speaker 1 00:14:51
Okay. For example, I've created a forecasting agent, for example.

Speaker 1 00:14:54
Okay. I have created some my weekly reporting agent.

Speaker 1 00:14:59
Am I right? So maybe XYZ agent, I can kind of go and select the agent, something like that.

Speaker 1 00:15:05
I'm going to publish it, create it separately.

Speaker 1 00:15:07
My tech team is going to do, but I can publish it over here.

Speaker 1 00:15:10
So whichever I need, I can kind of consume it.

Speaker 1 00:15:14
Think of that one.

Speaker 1 00:15:17
You are getting my point.

Speaker 1 00:15:19
It's like a marketplace from where I can kind of come and select whatever agents or actors I have.

Speaker 1 00:15:24
I can kind of come and select and I can use it.

Speaker 1 00:15:50
Sorry, you were saying something.

Speaker 2 00:15:56
Well, now we explore those things and then we'll come up with that answer.

Speaker 3 00:16:01
I got the ask, but we'll just explore and come back to answers.

Speaker 1 00:16:05
Yeah, yeah, that's completely fine.

Speaker 1 00:16:06
That's what even I'm thinking.

Speaker 3 00:16:26
All right. Is there anything else we want to discuss, Vishal?

Speaker 2 00:16:31
No, it's fine.

Speaker 3 00:16:35
All right. I think this is all from our end, Manoj.

Speaker 1 00:16:40
Okay. Ten of cool, then we'll catch up tomorrow.

Speaker 3 00:16:44
Sure.

Speaker 1 00:16:46
OK, bye-bye. Have a good night.

Speaker 3 00:16:48
Bye. Bye.

---

# PART B — End-to-end analysis, status & production thinking

## B0. The product in one line

Strata is a **wrapper/platform**: connect any data source → AI builds the ontology
(+ knowledge graph, semantic, context layers) → a person reviews, certifies and
publishes it → published ontologies live in a repository with unique IDs →
**AI agents consume them over MCP**. The client chooses where the published
ontology is stored (their DB, lakehouse, or Neo4j). Strata's USP is building and
governing the ontology, not owning the storage.

## B1. The product as the meeting described it (the target flow)

1. **Create** → name it, pick a dataset: pull tables from an available DB/warehouse,
   or upload flat files. Onboard a new database by configuring a connection.
   Max tables per ontology = **25** (decided in the meeting; tested at 30).
2. **Build** → AI agents process the data and produce an AI-powered ontology layer,
   grounded in three kinds of knowledge:
   - technical (how to build an ontology),
   - domain (the subject area),
   - process (how that domain/area works).
   If any is missing, the user can add it.
3. **Share → review → certify** → creator sends to a reviewer (e.g. Aryan), who
   explores, reviews and certifies. Draft until certified+published. (Same shape
   as the internal "rule repository" approval flow.)
4. **Publish** → store the certified ontology in a common, governed place. Open
   question in the meeting: **a DB? a lakehouse? Neo4j/GraphDB?** Manager wants it
   to be the client's choice (wrapper), leaning Neo4j for now.
5. **Consume** → agent teams select a certified layer and use it **via MCP**.
6. **Insight / consumption layer** (to rethink): chat with data, insight/report
   generation, decision flows, and **user-created/customizable agents** — like a
   **marketplace** of agents the user can publish and select.
7. **Two flows** (Aryan's point): a **data-layer** journey (onboard + build, then
   done) vs an **application-layer** journey (business user: chat, build/use
   decision apps over already-published ontologies). Currently combined; manager
   wants the insight/consumption side to be a separate focus (chat stays in data too).

## B2. What is DONE in development today

| Capability | State | Where |
|---|---|---|
| Connect data: flat files + databases (Postgres/MySQL/… as a *source*) | Done | `ontology/connect.py`, `ontology/anydb.py` |
| AI-powered ontology build from data | Done | `ontology/simple.py`, `ontology/meaning.py` |
| Knowledge graph, semantic, context layers | Done | `knowledge_graph/`, `semantic/`, `context/` |
| Domain + process knowledge packs (foundation) | Done (partly) | `knowledge/domain.py`, `knowledge/process.py` |
| Draft → submit → review → certify → publish lifecycle | Done | `ontology/lifecycle.py`, `api/lifecycle_routes.py` |
| Repository of published ontologies, unique `id@vN` | Done | `api/lifecycle_routes.py`, `pages/repository/` |
| Agents read published only; version pinning | Done | `api/mcp_server.py`, registry |
| **Serving / access layer = MCP** (stdio + HTTP `POST /mcp`, per-agent key + scope, least-privilege tools) | Done & tested | `api/mcp_server.py`, `backend/app/mcp/` |
| Agent presets + connect snippets (Claude Desktop, Cursor, curl) | Done | `api/server.py`, `agent/` |
| Chat in every layer (ontology/semantic/context) | Done | per-layer chat |
| Scheduled refresh of published ontologies (data changed → new draft/review; auto-republish if only numbers moved) | Done | `ontology/refresh.py` |
| Download published ontology as a bundle (definitions + ontology-as-code + optional graph) | Done | `ontology/bundle.py` |
| Runs with **no Postgres/Docker** (embedded DuckDB), huge data builds the **full graph by spilling to disk** | Done | `knowledge_graph/store.py`, `backend/app/db/duck.py` |
| Standalone data generator (any domain, any scale, AI-designed) | Done | `data_generator/generate_data.py` |

**Net:** the full **build → review → certify → publish → repository → consume-over-MCP**
chain works end to end in development, embedded, on a single machine.

## B3. What is PENDING (features)

| Item | From the meeting | Size |
|---|---|---|
| **25-table cap** on create | "for now 25 max" | Small |
| **Publish export to the client's store** (Neo4j / lakehouse-Parquet / DB) | the big open question | Big |
| **Auto-generate domain + process ontology from the data** (understand data → infer domain → generate), with bring-your-own as an option | the "3 knowledge dimensions" + "provision users to add" | Medium |
| **Two-flow split**: data-layer (build) vs application-layer (consume) | Aryan's segregation point | Medium |
| **Insight section rethink**: forecasting/reports, agentic/decision flows | "consumption layer, not static" | Medium/large |
| **User-created agent marketplace**: users build/customize/publish their own agents; others select & consume | Manager's "marketplace" idea | Large |

## B4. The open architecture question — storage / publish target

Researched this directly (Neo4j, Kùzu, DuckDB/DuckPGQ, Parquet/lakehouse, GraphRAG).

**Conclusion: do not marry one database.** Keep an embedded columnar engine as the
source of truth and make **publish a pluggable export** to the client's choice.

- **Neo4j / GraphDB** — needs a running server, single write leader (writes don't
  scale out), super-node slowdowns, memory-bound; Enterprise for clustering.
  → good **export target** for clients who already run it, **not** the core engine.
- **DuckDB (current) + DuckPGQ** — embedded, columnar, spills to disk, no server;
  proven to build a 1.45M-node / 2.45M-edge graph in ~5s under a 1GB limit.
  → **keep as source of truth**.
- **Kùzu** — the embedded "DuckDB for graphs", billions of edges, Cypher; but the
  core repo was **archived Oct 2025** (Apple acquired the team); successor
  LadybugDB is young. → future upgrade only if deep multi-hop traversal is the need.
- **Parquet / lakehouse (Apache GraphAr style)** — graph as Parquet files the
  client stores anywhere; most flexible for huge data. → **best default publish
  target**.

**Recommendation:** source of truth = DuckDB (add DuckPGQ when Cypher is needed);
publish = pluggable export, default **Parquet/lakehouse**, plus **Neo4j** and plain
**DB** targets. MCP serves on top. That is exactly the "wrapper" USP.

## B5. The bigger point — DEMO tier vs PRODUCTION tier

The embedded-DuckDB-on-a-laptop setup is the **demo/POC tier**, not production.
Production is multi-user, multi-tenant, huge data, hosted. Picking one database
(DuckDB *or* Postgres *or* Neo4j) is the wrong call because these are two worlds.

**The product move: a storage abstraction (ports & adapters).** The app talks to a
`GraphStore` / `Catalog` interface, not to DuckDB directly. Implementations:

- `EmbeddedStore` → DuckDB file (laptop/demo) — exists today.
- `CloudStore` → object storage (Parquet) + a managed metadata DB (Postgres/cloud)
  for registry, lifecycle, users, auth — production, multi-tenant.
- `PublishTarget` → Neo4j / lakehouse / client DB — the wrapper export.

Then **"which database" is a deployment config, not a rewrite.** This reconciles
"we removed Postgres for the laptop" with "production needs scale": Postgres (or a
managed DB) returns in production **behind the interface**, while the laptop stays
embedded.

### Production tiers

| Plane | Demo tier (now) | Production tier |
|---|---|---|
| Authoring (build → review → certify) | DuckDB file | Hosted service + managed metadata DB (registry, lifecycle, users, auth) |
| Graph data (the huge part) | DuckDB, spills to disk | Object storage + Parquet/lakehouse (elastic, no row ceiling) |
| Serving (agents via MCP) | in-process MCP | MCP as its own scalable service over the scaled store |

## B6. Production gaps (the real work, beyond features)

| Gap | Why it matters |
|---|---|
| **Storage abstraction / adapters** | So the same code runs embedded (demo) and cloud (prod) without a rewrite |
| **Multi-tenancy + isolation** | Many clients on one platform; per-tenant data, keys, quotas |
| **Auth / RBAC** | Real login, roles (creator / reviewer / consumer), SSO |
| **MCP serving hardening** | Own service, multi-tenant keys, rate limits, usage metering, serve off the scaled store |
| **Cloud store adapter** | Object storage + managed DB; backups, migrations, HA |
| **Publish-target connectors** | Neo4j / lakehouse / DB export, tested against real client infra |
| **Observability** | Logs, metrics, tracing, cost controls |
| **Scheduling at scale** | The refresh scheduler as a proper job runner, not an in-process thread |

**Straight framing for the manager:** most of the *features* in the vision are built
and tested in development. The remaining production work is not "which database" —
it is **the storage abstraction, multi-tenancy, auth, and hardening the MCP serving
service**. The database is an implementation detail behind the interface; the demo
runs embedded on a laptop, production runs hosted on cloud storage + a managed DB,
and both publish to the client's chosen store.

## B7. Recommended order of work

1. **Storage adapter interface** (prevents a production rewrite) — highest leverage.
2. **25-table cap** (quick, decided).
3. **Publish export**: Parquet/lakehouse first (DuckDB-native, easy), then Neo4j.
4. **Auto-generate domain + process ontology from data** (the "3 knowledge dimensions").
5. **Two-flow split** (data vs application/consumption).
6. **Insight section rethink** + **user agent marketplace** (largest, exploratory).
7. **Production hardening**: multi-tenancy, auth, MCP-as-a-service, cloud store, observability.

## B8. Open decisions to bring back to the manager

1. **Publish/storage target** — recommend *pluggable export*, default Parquet/lakehouse,
   Neo4j optional. (The meeting's #1 open question; Manoj asked the team to try and recommend.)
2. **Separate Insight/consumption section** from the data-build flow — recommend yes.
3. **Agent marketplace** scope + tech stack — on our platform, user-created/customizable agents.
4. **Hosting model** — the meeting said "we are not offering this as a cloud service"
   today, but the production architecture above assumes a hosted option; confirm whether
   production is client-hosted (on-prem), SaaS, or both.
