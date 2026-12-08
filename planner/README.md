# Communicate your change (Apps Script tool)

A private web app for invited users. Someone describes a change that is good for
students; the tool finds related votes, trustee remarks in the minutes, and automatic
meeting-audio passages in the public voting-record site, and asks Gemini for:

- what the record shows on the topic,
- ways to present the change, and questions trustees have raised on related items,
- a draft email, public comment, or letter addressed to the whole board,
- an "On the record" panel with the same facts for every current trustee: their votes on related items and their related remarks, or a plain note that there are none. It never guesses positions. "Tell me more…" lists the records; an optional AI summary reports only what they show,
- what the record does not show.

Every point links to the record it rests on: the vote, the minutes, the video second.
Links come from the data, never from the AI.

**Guardrails.** These are written into the prompt in `Code.gs` (`RULES`):
- Use only the records.
- Never characterize motives or predict votes.
- Treat every trustee the same.
- Address the whole board.
- Flag automatic transcripts.

**Privacy.** Descriptions are sent to Gemini and are not stored by the tool.

## Setup (about 10 minutes)

1. **Create the project.** Go to https://script.google.com and click **New project**. Rename it "CVUSD board record helper".
2. **Add the code.** Add the three files from this folder:
   - **Code.gs**: replace the contents of the default `Code.gs` with this folder's `Code.gs`.
   - **Index.html**: click **+** next to Files, choose **HTML**, name it `Index` (no `.html`), and paste `Index.html`.
   - **appsscript.json**: open **Project Settings** (gear icon), tick **Show "appsscript.json" manifest file in editor**, then paste `appsscript.json` over the existing contents.
3. **Add the settings.** Go to **Project Settings → Script properties → Add script property** and add:
   - `GEMINI_API_KEY`: your key from https://aistudio.google.com/apikey. You paste it here yourself. It never goes in the repo.
   - `ALLOWED_EMAILS`: the Google accounts allowed to use the tool, separated by commas (include your own).
   - Optional:
     - `ALLOWED_DOMAIN`: allows every account in one domain.
     - `GEMINI_MODEL`: leave it unset to use the newest Gemini Flash model your key can use (found automatically, so retired models don't break the tool). Set it only to force one model.
     - `DAILY_LIMIT`: requests per person per day. Defaults to 25.
4. **Deploy it.** Click **Deploy → New deployment**, then the gear → **Web app**. Use these settings:
   - **Execute as:** Me
   - **Who has access:** Anyone with Google account. (If every user is in one Google Workspace domain, choose that domain instead.)

   Click **Deploy** and approve the permissions. It asks to "connect to an external service" (the public site and Gemini) and to "see your email address".
5. **Share it.** Open the **Web app URL** and try it. Send the URL to the people on your list. Anyone not on the list sees "limited to invited users".

**If an invited person is refused.** Google sometimes hides a visitor's email from a script that runs as the owner. This happens for personal Gmail accounts outside the owner's domain. The tool then refuses them, because it fails closed. To fix it, redeploy with **Execute as: User accessing the web app**. Each person then approves the permissions once.

## Updating

- **The data.** The tool reads the live public site (`data.json`, `remarks.js`, `speech.js`), so it updates whenever the site does. Nothing to do here.
- **The code.** From this folder run `clasp push -f`, then `clasp deploy -i <deployment id> -d "<note>"` (the id is in CLAUDE.md). Without clasp: paste the new files, then **Deploy → Manage deployments → Edit (pencil) → Version: New version**. The URL stays the same either way.
- **The app** opens on a **Voting record** tab (the public site) with a **Communicate your change** tab beside it.

## Cost

Each request makes two Gemini calls: one picks search words, one writes the suggestions, with about 70 records of context. On `gemini-2.5-flash` that is a fraction of a cent per request. `DAILY_LIMIT` caps use per person.
