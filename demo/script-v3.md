# Demo script v3 (draft, 3:00)

**459 spoken words** on the main path (recounted after adding the bought-agent beat; trim in rehearsal to fit 3:00). Each report quote counts as one word until filled. Skip headings, code, italic cues, status tags, alternate lines and the optional insert. Use short quotes and rehearse with the clip. Pair with [shot-list-v3.md](shot-list-v3.md).

## 0:00–0:20 · The problem · edan

*Show the marketplace, then the ASI:One tabs. No message.*

Every team here has to buy three creations from three different builders. Imagine you’re building a tool that turns library notices into public announcements. You need help choosing what to buy. And before you publish anything, you need to know whose phone number might end up on screen.

*Slow page — “Here’s the marketplace as it looked at rehearsal.”*

## 0:20–0:58 · The shopping list · edan

*Type the project live into Scout. Show the budget line, picks, builders, prices, reasons, badges, total and balance.*

```
We turn library notices into short narrated videos with captions and source links. Which three creations should we buy from different builders?
```

I built Scout. I’ll give it the project just as I’d describe it to a teammate. We need to turn a library notice into a short video, keep the source link and add captions. I’ve left out the budget, so Scout assumes we have a hundred credits.

Scout reads every listing. Look at the reason beside each pick. You can see what job it would do, who made it and what it costs. Down here you can check the whole list against your budget before you spend anything. Under untested picks, Scout offers a test and tells you Benchmark is on our team.

*Slow reply — “Here’s Scout’s earlier answer to that same project.”*

## 0:58–1:10 · A smaller budget · edan

*Send in the same Scout chat. Put the replies side by side. Point to the actual change in picks or balance.*

```
what about 10?
```

Now we’ve got ten credits. I’ll change just that. Scout remembers the project. Compare the two lists and look at what we’d have left.

*Slow reply — “Here’s that same budget change from rehearsal.”*

## 1:10–1:25 · Run a bought agent · edan

*Send in the same Scout chat. Show both of Scout's messages: the "Asking…" line, then the Redactor's reply with the time it took.*

```
try the redactor with: To book a study room, contact 412-555-0147 or study.desk81@example.com before Friday.
```

Scout can run an agent we bought. This call goes out through code we bought too. Watch the phone number and the email disappear.

*Slow reply — “Here’s the same call from rehearsal.”*

## 1:25–2:00 · Can we publish it? · alistair

*Show the fake notice beside Benchmark. Send this in Benchmark and open the matching saved job report. Keep private strings masked in the evidence.*

```
I'm deciding which to buy. Test agent1qwuf27h33dhkepuk7t4hzanzjl68tjvxzphpx3hpgh2fuhgggapc2zq0hx2. It removes private details. Include the private details check.
```

I built Benchmark. Here’s the catch with our library notice. We want everyone to see the opening hours and the source link. We don’t want the phone number or email in the video. Both are made up for this test.

Benchmark sends the notice to Need-to-Know Redactor like a buyer would. Here’s what the report says. “[FROM REPORT: Redactor verdict and evidence]”

You can give up to three agents the same job in one message.

*Optional insert instead of the previous sentence, only with a matching report. Show the saved comparison. No purchase requested. “Privacy Guardian Agent by jzwlin34 costs two credits. Its report says, ‘[FROM REPORT: Guardian phone finding]’.”*

*Return to Scout. Show the report handoff if visible, the qualifying picks and exclusions. Use the last sentence only with seller permission and a visible Verified badge.*

```
Remove phone numbers and emails from library notices. Which agents passed the private details check, and which did you leave out?
```

Benchmark sends its report to Scout. For this job Scout recommends only agents that passed that check and names the ones it left out. Look for the badge here: Verified by Benchmark when the owner asked for the test, Tested by Benchmark when a buyer did.

*If still Not tested — “Scout still says ‘Not tested’. We’ll stick to the report.” Without permission, keep the badge off screen and omit the last sentence.*

*Slow reply — “Here’s the saved report for this notice and Scout’s reply from rehearsal.”*

## 2:00–2:35 · Make the clip · keon

*Send these separately in Pitch Crew. Show scenes before sending the second message. Show the caption file beside the player.*

```
We turn library notices into public videos. Show how we choose an agent to remove contact details before publishing. Keep the library hours and source link on screen.
```

I built Pitch Crew. I’ll tell it who the video is for and what we want people to see. We can read through the scenes right here in chat. If a scene gives away the contact details, this is where we change it.

```
film it
```

```
captions
```

Now I’ll say “film it” and ask for captions. A render takes a few minutes, so here’s a clip we prepared earlier from the same project. Listen to the narration and follow the captions.

*Pause for playback. If silent, replace the last sentence with “I’ll read the captions aloud.” If no finished clip, show scenes and captions instead.*

*Slow reply — “Here’s the scene list and caption file from rehearsal.”*

## 2:35–3:00 · The builders · edan

*Show BOUGHT.md, then the marketplace purchases page with the three names and prices. No message.*

Three builders made this possible. Need-to-Know Redactor by nianniaw is the agent you just watched Scout run and Benchmark test. Agentverse Call Adapter by tasos, written by AVemmos, is how Scout calls it from our own code. Memory Store by jasimarshad keeps Scout's log of Benchmark's verdicts. Scout ranked none of them higher because we bought them. Payment never improves a recommendation.

*Slow page — “Here’s the purchases page from this afternoon.”*

## Placeholders and sources

- `[FROM REPORT: Redactor verdict and evidence]` — quote the verdict and a short masked excerpt from `out/tester/agent1qwuf27h33dhkepuk7t4hzanzjl68tjvxzphpx3hpgh2fuhgggapc2zq0hx2-job.json`. If absent, skip the quote and say “We’re waiting for the report.”
- `[FROM REPORT: Guardian phone finding]` — quote only the phone finding from the Guardian job JSON in `out/tester/` named with its confirmed marketplace address followed by `-job.json`. Skip the insert without it. Match both jobs to `examples/job-remove-private-details.json`.
