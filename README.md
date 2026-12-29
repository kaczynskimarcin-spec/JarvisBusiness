# JARVIS Business

**Python · FastAPI · PostgreSQL · React · TypeScript · Docker Compose**

I wanted to see how far a team of AI agents could take a product idea before I had to step in. JARVIS runs locally and shows me who’s working, what they’ve handed off and which decisions are mine.

![The Manager has handed the brief to Product Creator on the nine-agent map](docs/screenshots/agent-map.webp)

## Prototype and quality checks

I rendered this 9 cm French bulldog in Blender from a JARVIS-generated STL. The mesh was watertight and formed a single piece, but the quality review caught two issues. The breed was hard to recognize and the instructions listed the wrong length. The model remains an unprinted prototype.

![Sleeping French bulldog seen from an angle, the front and the back](docs/screenshots/bulldog.jpg)

## From a brief to a first draft

Take a photography studio. How do you keep track of shoots and delivery dates when several clients are waiting for their photos?

That’s the question I put in the sample brief below. The team researches the problem and estimates costs. The Manager and an independent reviewer assess the idea separately. If it goes ahead, Product Creator builds the files and Quality checks them. The team can make up to three rounds of revisions.

| Sign in | Sample brief in test mode |
| :---: | :---: |
| [![Local sign-in screen](docs/screenshots/login.jpg)](docs/screenshots/login.jpg) | [![Campaign goal and limits for a photography studio](docs/screenshots/campaign-brief.jpg)](docs/screenshots/campaign-brief.jpg) |

I approve spending and decide whether to publish. After each campaign, I can review what the team learned, even if it stopped early.

## Run locally

On Windows with Docker Desktop running, use `.\start.cmd` from PowerShell. Open [localhost:8100](http://localhost:8100) and sign in with the tokens from your local `.env`. The default test mode makes no paid API calls.

[Agent workflow](docs/agent-collaboration.md) · [Product checks](docs/PRODUCT_STUDIO.md) · [Architecture](docs/PROJECT_STRUCTURE.md) · [Runbook](docs/runbook.md)
