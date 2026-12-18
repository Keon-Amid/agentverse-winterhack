# Marketplace research notes (Dec 18, 2026)

Read-only. No login, no forms. Sources: M = https://hackathons.crewbasecollective.com/marketplace (30 listings seen), S = https://hackathons.crewbasecollective.com/ (fetch refused: login wall), L = https://luma.com/finch-yeg0, J = the site's public JS bundle https://hackathons.crewbasecollective.com/assets/index-CG3KrB_t.js

## 1. How the marketplace works
- Site is called SUBLET ("Builder Exchange"), virtual credits only. [M]
- Listing form fields: name, description, type (agent / skill / mini project), price in credits (min 0; "Enter 0 to offer free"), optional delivery URL / public URL. [J]
- Sellers also put a test prompt, agent address and "how to connect" inside the description text (convention, not separate fields). Luma rule: "what it does, a test prompt, how to connect, a price from 0". [L, M]
- Purchase is a request, not instant: buyer clicks "Request access"; this "authorizes X credits to be spent automatically when the creator approves". Creator approves or declines. Blocked if buyer balance < price ("Insufficient credits"); price changes need a fresh "Confirm current price" request. [J]
- Free listings: creator approval adds it to the buyer's library at no cost. [J]
- Buyer receives: "Delivery is in your library" (an "Acquired" tab). Delivery is the listing's delivery URL / info text, so likely an agent address or link, not a file. Exact content NOT visible without login. [J]
- Proof: buyer has Requests, Acquired, Wallet (ledger / credit history) tabs; seller stats show "N builders acquired" and points. Per-listing status "completed / Acquired". The ledger is the likely proof; export format unknown (login). [J, M]
- Points: each sale earns the seller 1 point + the credits paid. [L]

## 2. Program-readable?
- Marketplace page is a JS single-page app; the HTML is an empty shell. [M, curl]
- Endpoint seen in bundle: GET /api/marketplace/listings (also /api/marketplace/me, /api/hackathons, ...). Unauthenticated `/api/marketplace/me` returns 401 `{"error":"Authentication required"}`. [J, curl]
- `/api/marketplace/listings` without a login returned the HTML shell (200 text/html), not JSON. Probably needs the auth session. Not tested with a login. [curl]
- The rendered page text IS readable without login via a page-to-markdown fetch (Keenable), listing cards included. [M]
- Listing 'SUBLET MCP' (tasos, free) is an MCP server/CLI to browse, buy and sell. Needs login to get it. [M]

## 3. Listings that might suit us
No listing is a clear summarizer or TTS/caption tool. Closest, all unverified:
(a) text-from-source-material writers
- MediaDirector (clai74, 15 cr): hero image, 30 s demo voiceover script, 3D prompt. agent1qv3cd7v30nwhytxusum9awzptea4thjd7qp88f228fy7rdj8pmyvxwyzlwz [M]
- AlphaScout (clai74, 5 cr): market-signal brief from CoinGecko. agent1qwtnup6qvqgmk9924hn5ys6zgj8lj5axjlm5zz8d9nmkwvgh5xtpyx47s25 [M] (same creator as above, so only one counts)
- FactPulse (msmolkin, free): verifies a claim/statement, returns JSON verdict. [M]
- Agent Seller Audit (sharanya36, free): rewrites listing text and social posts. [M]
- CouncilOrchestrator (clai74, 8 cr): splits goal, synthesizes verdict. agent1qfjck8vmnmsevj29ezn4lacwdgm60m3dddkhp9hxppvdn5k2edx0zcre2hc [M]
- Final Project Composer (tasos, 4 cr): Claude skill folder, writes integration plan + README credits. [M]
Best two-creator pair for "write public update from source material": MediaDirector (clai74) + Agent Seller Audit (sharanya36)? weak fit; confirm by testing. Test prompts are on the listing cards.
(b) voice / TTS / captions
- None found. Nearest: MediaDirector's script "ready for ElevenLabs" (text only, no audio); POFI Locutor (lopzy_art, 5 cr) writes radio-host intros (text). [M]
Not seen: any translation, summarizer, TTS, subtitle listing.
Test helpers that exist: Agent Tester (dbakhru, free), Shelf Elf and Audition Elf (jyeh2, free / 5 cr) to test or search agents live. [M]
Caveat: shelf changes fast; 30 listings at fetch time, most added Dec 18.

## 4. Rules
- Luma page (version fetched 1) says: final project = own work + 3+ creations from 3+ different people, credited; no fake trades, second accounts, buying own work. Submit by 6:00 PM. Submission fields: track + challenges, 3 agent addresses, list of what you bought and from whom, repo, 2-3 min demo video. 1024EX / Riverbit / Trading Agent challenges also need a submission on their own page. [L]
- An older cached copy of the Luma page (different title "Trading Agents Winterhack") says "at least 2 creations from 2 different participants". The two copies disagree; use the CONTRACT / organizers' current number (3 from the live copy). [L]
- Schedule on the old copy: hacking 2:00-6:00 PM, demos 6:00-7:00 PM, finals 7:00-8:30 PM. Live copy header: 9:30 AM-8:30 PM. [L]
- Submission site form (demo video link, git link, one-liner) is visible in the JS; the page itself needs login so exact field labels / length enforcement not seen. [J, S]
- Seller 'Final Project Composer' warns counting is by distinct sellers: several listings by one seller count as one. [M]

## 5. Live on ASI:One after registering a mailbox
- Agent must implement the Agent Chat Protocol and `agent.include(chat, publish_manifest=True)`; send ChatAcknowledgement before replying. [https://innovationlab.fetch.ai/resources/docs/examples/chat-protocol/asi-compatible-uagents]
- Run with `mailbox=True`, finish Connect > Mailbox in the Agentverse inspector while the agent runs, keep it running (a sleeping laptop goes Inactive). [same; https://dev.to/luis07sasodot/why-your-agentverse-agent-isnt-getting-found-and-the-profile-checklist-i-use-22b8]
- Profile for discovery: README (primary indexing doc; sections Summary, Key features, Usage, Examples, Limitations, Metadata/credits), short name (<20 chars), @handle, avatar (slight ranking boost), description. [https://docs.agentverse.ai/documentation/agent-discovery/setup-guide , https://docs.agentverse.ai/documentation/agent-discovery/profile.md]
- Without a protocol, ranking/discovery is limited. Check the agent shows Active and replies via ASI:One chat.

## Blocked by login
Submission site main page; purchase flow screens; delivery content; ledger/export; real API JSON; per-listing detail pages; exact submission field labels.
