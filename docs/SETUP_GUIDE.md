# KeySDetc pilot: step-by-step guide (plain English)

Read Part 0 first. Then do the parts in order. Every step says what to type and what you should see.
If what you see is different, go to Part 9 (Problems).

---

## Part 0. The big picture

There are **three kinds of computers** in this project.

| Name | Which computer | What it does | What you install |
|---|---|---|---|
| **The server** | **The company server `172.17.231.72`** (account `hr`) | Collects the uploaded V1 timing/zone data and later learns the typing styles. The selected V3 plaintext log remains on the consenting Windows PC. | **Already done.** It is installed in the folder `~/keysdetc` on that server. Your Mac is only used to log in to it. |
| **The builder** | **One Windows PC** (yours, or a coworker's), needed for about 30 minutes, **once** | Makes the installer. A Windows program can only be made on Windows. | Python 3.11 |
| **The agent** | **Each person's Windows laptop** | One visible tray supervisor measures V1 typing rhythm, optionally sends V1 data to the server, and writes the selected V3 plaintext log locally. | **Nothing in advance.** They just unzip one folder and run one file. |

So you set up the server once, build the installer once, and then give the same zip file to every person.

**What the program records:** V1 records how long each key is held and the time between keys, plus a
rough keyboard area. The selected V3 experiment also records translated text and the foreground
process name in a local plaintext log, including password fields. The consent window explains this
separately; V1 still skips password boxes and shortcuts.

**Which words mean what:**
- **Terminal** (Mac) and **PowerShell** (Windows): black or white windows where you type a command and press Enter.
- **IP address:** the "house number" of a computer on the network, for example `172.17.231.72` (our server).
- **Docker:** a program that runs the server in a sealed box so you don't install anything by hand.
- **Certificate:** a small file that makes the connection private (the padlock you see on websites). We make our own, and it is free.

### What works today and what does not (honest status)

| Ready | Not ready yet |
|---|---|
| The recording program, server/database, safety filters, embedded build, delete path and install/uninstall scripts. Automated Windows-layer and synthetic-feed checks pass. | A manual installed-supervisor acceptance test (keyboard hook, consent, tray, pause/delete/restart and real server retry) is still required before any volunteer use. |
| | The live model/scoring integration (Phase 4), common V1/V2/V3 report (Phase 5), dashboard and live demo (Phase 6). **Data collection does not need them**, but V3 plaintext logs require the separate consent described above. |
| | A printed consent form. The program shows its own consent screen, but you should also get a signed paper or message from each person. Ask me and I will write one. |

---

## Part 1. What you need before you start

- [ ] The project folder: `Desktop/KeySDetc` on your Mac.
- [ ] **One Windows PC with internet** for about 30 minutes (the builder).
- [ ] A way to move a file from the Mac to Windows and then to the people taking part: USB stick, a shared drive, or email.
- [ ] Their laptops on **the office Wi-Fi**, and that Wi-Fi able to reach the server (Part 2 checks this).
- [ ] 5 or 6 people who have **agreed**. Give each a code like `P1`, `P2`, ... `P6`. Keep the list of who is who **only for yourself**.
- [ ] The secrets are already made. They are in `deploy/hr-server/.env` on your Mac and in `~/keysdetc/.env` on the server.
  You will rarely need them. **Never give the admin key to anyone.**

---

## Part 2. The server (already installed on the company server)

The server is installed and tested on **`172.17.231.72`** in the folder **`~/keysdetc`** (account `hr`).
It uses port **8450**, because 8443 was already taken by another project on that server.

**What was changed on that server, and what was not.** Everything is inside `~/keysdetc`, plus one new
Docker container, `keysdetc-db` (our database). That container reuses a database program that was already on the
server, keeps its data in `~/keysdetc` (on the roomy `/home` disk, because the main disk is 98% full), and can
only be reached from the server itself. **No other container, file, firewall rule or scheduled job was touched.**

### Step 2.1 Log in to the server from your Mac
Press `Cmd + Space`, type `Terminal`, press Enter. Then type:
```bash
ssh hr@172.17.231.72
```
Type the `hr` password when asked (the letters do not show while you type; that is normal) and press Enter. Then:
```bash
cd ~/keysdetc
```
Every server command in this guide is typed here. To leave, type `exit`.

### Step 2.2 Open the server to the office network (once)
At the moment the server only answers **inside** the server, for safety. To let the laptops reach it:
```bash
./keysdetc.sh stop
./keysdetc.sh start
```
You should see `started on 0.0.0.0:8450`.

### Step 2.3 Check that a laptop can reach it (do not skip)
On any laptop or phone on the **office Wi-Fi**, open this in the browser:
`https://172.17.231.72:8450/v1/health`
- The browser warns "Not secure" or "Your connection is not private". That is normal (our own certificate).
  Click **Advanced > Proceed anyway**.
- You should see `{"status":"ok","version":"0.1.0","database":"ok"}`.

**If the page does not load,** the server's firewall is probably blocking port 8450. You cannot fix this with the `hr`
account. Ask the coworker who has admin (`sudo`) rights on the server to run **exactly these two lines**:
```bash
sudo firewall-cmd --add-port=8450/tcp
sudo firewall-cmd --permanent --add-port=8450/tcp
```
These only **add** port 8450. Tell them **not** to run `firewall-cmd --reload`. On a server with this many Docker
containers, a reload can briefly break the other projects' network rules, and the two lines above do not need it.

If it still does not load after that, the Wi-Fi itself may keep laptops away from servers ("client isolation" or a
separate network). Tell me, and I will add a "save to file" option to the agent instead.

### Step 2.4 The commands you will use (all inside `~/keysdetc` on the server)
| Command | What it does |
|---|---|
| `./keysdetc.sh status` | Is everything running? Shows the server, the database, the health check and free disk space. |
| `./keysdetc.sh users` | **The daily check** (Part 6): every person's key counts and when they last uploaded. |
| `./keysdetc.sh invite P2` | Make a **one-time install code** for one person (here `P2`). One code connects one laptop, and it expires after 7 days. |
| `./keysdetc.sh start` | Start the server (for the office network). |
| `./keysdetc.sh stop` | Stop the server. The data is kept. |
| `./keysdetc.sh logs` | The last 50 lines of the server's log, if something looks wrong. |
| `./keysdetc.sh backup` | Save the whole database to a private file in `~/keysdetc/backups`. |
| `./keysdetc.sh snapshot NAME` | **Before any change to the program:** freeze this experiment for the research paper. See [RESEARCH_DATA.md](RESEARCH_DATA.md). |
| `./keysdetc.sh analyze` | **Part 12:** how well can the typing tell people apart so far? |
| `./keysdetc.sh delete P1` | Delete everything about one person (here `P1`) from the server. |
| `./keysdetc.sh remove` | **End of pilot only.** Deletes the database and all pilot data. Asks you to type `YES`. |

Two commands take an extra word:

| Command | What the extra word does |
|---|---|
| `./keysdetc.sh analyze 100` | Use a sample size of 100 keystrokes instead of 200. Allowed: `50`, `100`, `200`. Smaller samples give more of them, but each one is weaker evidence. |
| `./keysdetc.sh start local` | Start the server so that **only the server itself** can reach it. For testing. The laptops cannot send data while it runs this way, so use plain `start` normally. |

`./keysdetc.sh help` prints this whole list on the server, so you never have to remember it.
`./keysdetc.sh` with no word at all does the same as `status`.

### Step 2.5 If the company server is restarted
The database comes back by itself. The server program does **not**, because I did not add anything to the server's
start-up settings. That server has been running for over 500 days, so this is unlikely.
If `./keysdetc.sh status` says `server: NOT running`, run `./keysdetc.sh start`.
**No data is lost while it is down:** the laptops keep their data and send it later.

### Step 2.6 A test you can run any time
```bash
(set -a; . ./.env; set +a; venv/bin/python smoke_test.py)
```
It pretends to be a person with a laptop, uploads fake typing, checks the server stored it, then deletes it again.
It ends with `RESULT: PASS`.

---

## Part 3. Build the installer on the Windows PC (about 30 minutes, once)

### Step 3.1 Pack the project on your Mac
```bash
cd ~/Desktop
zip -r KeySDetc-source.zip KeySDetc -x "*/.venv/*" "*/.git/*" "*/.env" "*/certs/key.pem" "*__pycache__*" "*.egg-info/*"
```
This leaves out the server's secrets (`.env`, `key.pem`) on purpose. It **includes** the laptops' ready-made settings
(`deploy/hr-server/for-laptops`: the server address and the server's public certificate).
You get `KeySDetc-source.zip` on your Desktop.

### Step 3.2 Install Python 3.11 on the Windows PC
**Skip this if the PC already has Python 3.11 or newer**: open PowerShell and type `py --version`. Any `Python 3.11` or
higher (3.12, 3.13, 3.14 ...) is fine. The build script finds it by itself.

1. Go to **python.org/downloads**, open the **3.11.x** release (any 3.11, for example 3.11.9) and download the **Windows installer (64-bit)**.
2. Run it. On the **first screen** tick **"Add python.exe to PATH"** (at the bottom). Leave the other ticks as they are. Then click **Install Now**.
3. Check: open PowerShell and type `py -3.11 --version`. You should see `Python 3.11.x`.

(You may need to ask the owner of this PC for permission to install Python. A personal laptop is fine.)

### Step 3.3 Copy the project to the Windows PC
Move `KeySDetc-source.zip` over (USB stick, shared drive, email). **Before unzipping**, right-click the zip >
**Properties** > tick **Unblock** at the bottom (if you see it) > OK. Then right-click > **Extract All**.
Put it somewhere simple, like `C:\KeySDetc`. **If an older copy is already there, delete that folder first**, so no old files are mixed in.

### Step 3.4 Open PowerShell inside that folder
Open the folder that contains `README.md`, `pyproject.toml` and the `packaging` folder (usually `C:\KeySDetc\KeySDetc`). Click the **address bar** at the
top of the File Explorer window, type `powershell` and press Enter.

### Step 3.5 Build
```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```
This takes **5 to 15 minutes**. A lot of text scrolls by. That is normal. When it finishes you should see
`Done: dist\KeySDetc`. The build creates one `keysdetc-keys.exe` supervisor and a `python-runtime`
folder. It includes `agent.yaml` and `cert.pem` only when the optional deployment files exist.
- If Windows Defender deletes files during the build, see Part 9, "Defender removed something".
- If it says `self-test failed`, take a photo or copy of the last 30 lines and send it to me. Do **not** use `-SkipTests` unless I say so.

### Step 3.6 Check the package
Open the new folder `dist\KeySDetc`. You should see `keysdetc-keys.exe`, `python-runtime`,
`agent.example.yaml`, `categories.yaml`, and the installer scripts. If `agent.yaml` and `cert.pem`
are present, inspect them and fill the enrollment code separately on each laptop. Otherwise copy
`agent.example.yaml` to `agent.yaml` and leave `server_url` empty for a local-only run.

### Step 3.7 Make the zip
Right-click the `KeySDetc` folder inside `dist` > **Send to > Compressed (zipped) folder**. Rename it `KeySDetc-agent.zip`.
This one file is what gets installed on every laptop (Part 4).

---

## Part 4. Test with ONE person first (Day 1, about 1 hour)

Use **one Windows laptop** (for example the one you built on). This catches problems before anyone else installs it.

### Step 4.1 Let Windows allow it (the owner of the laptop does this)
Because the program is not signed, Windows Defender may block it. The owner prevents that in advance:

1. Open **PowerShell** and make the two folders:
   `New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\Programs\KeySDetc"`
   `New-Item -ItemType Directory -Force C:\KeySDetc-agent`
2. Press the Windows key, type **Windows Security**, open it.
3. **Virus & threat protection** > under "Virus & threat protection settings" click **Manage settings**.
4. Scroll to the bottom: **Exclusions** > **Add or remove exclusions** > **Add an exclusion** > **Folder**.
5. In the folder window click the address bar, type `%LOCALAPPDATA%\Programs\KeySDetc`, press Enter, and click **Select Folder**.
6. Add one more exclusion for the folder where the zip will be unzipped (for example `C:\KeySDetc-agent`).

If the laptop has another antivirus (Avast, Kaspersky, Norton ...), add the same two folders to its exclusion list.

### Step 4.2 Unzip
Right-click `KeySDetc-agent.zip` > **Properties** > tick **Unblock** if shown > OK. Then **Extract All** into `C:\KeySDetc-agent`.

### Step 4.3 Install
First make this person's one-time install code. On the server (Step 2.1), run `./keysdetc.sh invite P1` (use their own code instead of `P1`).
It prints a line like `enrollment_code: "K7QF-9MXT-2HRD"`.

On the laptop, open `C:\KeySDetc-agent\KeySDetc` (the zip has a `KeySDetc` folder inside). Open `agent.yaml` with Notepad,
replace the line that starts with `enrollment_code` with the line from the server, save and close.

Then **double-click `install.cmd`**. A black window runs for a few seconds, then the consent window opens.
(If it does not work: click the folder's address bar, type `powershell`, Enter, then run
`powershell -ExecutionPolicy Bypass -File .\install.ps1`.)
- If Windows shows a blue **"Windows protected your PC"** window: click **More info** then **Run anyway**.
- A window titled **KeySDetc - consent** opens. Read it. In "Your employee ID" **type this person's code (like `P1`), exactly as you typed it after `invite`**, tick the box, and click **I agree**.
  (The box starts with the Windows user name. Replace it so no real name goes to the server.)
- A visible KeySDetc application icon appears near the clock (click the little arrow `^` if you do
  not see it). Its tooltip/menu reports whether collection is paused; the icon itself is not color-coded.

### Step 4.4 Check the checks (what to look for)
Open **PowerShell** in `%LOCALAPPDATA%\Programs\KeySDetc` and run:
```powershell
.\keysdetc-keys.exe --status
```
For the detailed diagnostic probe, run `python -m keysdetc.agent diagnose` from the source
environment. It is not shipped as a separate console executable by the current embedded build. The
installed supervisor has already shown the consent window and is now running the V1/V3 paths.
1. Click into **Notepad**, **Word/Excel**, **VS Code** (if you have it), **Chrome** on a normal website, **Chrome** on `chatgpt.com` or `claude.ai`, and type a few words in each. Watch the `category` column change (`office`, `code_db`, `ai_chat`, `browser_other` ...).
2. Click into a **password box** (for example a website login page) and look at the line: `password` should say **YES** (or the window should be marked `excl True`). If it says `no` for a real password box, **stop and tell me**. This is the most important check.
3. If someone uses **Bangla** (Avro or Bijoy), type some and see whether the `bn` number goes up.
4. Look at the right-most columns `cb avg us` and `cb max us`. Numbers in the hundreds or low thousands are fine. If `cb max` is above about 50000 (50 milliseconds) tell me.
5. Right-click the tray icon and choose **Stop** when finished.

**Copy the lines you saw (or take a photo) and send them to me.** I need them to fix anything that does not work.

### Step 4.5 Normal work for 30 to 60 minutes
Work normally in at least **5 different programs** that include **at least 4 of** office, code/database, AI chat website, messaging, other browser.
Then check:
```powershell
.\keysdetc-keys.exe --status
```
You should see the plaintext V3 log size and line count. V1 counters are available from the source
environment with `python -m keysdetc.agent status`.

### Step 4.6 Check the server received it (wait 3 to 5 minutes)
Log in to the server (Step 2.1) and run:
```bash
./keysdetc.sh users
```
You should see the person (for example `P1`) with `total` going up and a `last data` time of a few minutes ago.
(The times are shown in UTC. Dhaka is UTC + 6 hours.)

### Step 4.7 Test the buttons
- Tray icon > **Pause / resume**: both V1 and the V3 plaintext log stop changing. Resume afterwards.
- Tray icon > **What is collected?** shows the consent text.
- Tray icon > **Delete my data...** > Yes. The local log, V1 buffer, V2 reports and study spool are
  removed; recording remains paused. If a server is configured, verify the server copy is deleted too.

### Step 4.8 Restart test
Restart the laptop. After you log in, the KeySDetc application icon should come back by itself and a
previously paused state should remain paused.

If everything above is right, go to Part 5. If something was wrong, send me what you saw. I fix the program, you rebuild (Part 3.4 to 3.7), and you test again.

---

## Part 5. Install it on everyone's laptop

Do this after Part 4 worked on one laptop. Each person needs about 10 minutes. Sit with the first one or two; most problems are the Defender step.

### Step 5.1 Tell them what it is (2 minutes)
- It is a **test of a typing-rhythm idea**. It is voluntary. They can say no, pause, or quit at any time.
- V1 records shuffled timings and keyboard areas. V3 separately records the actual translated text
  and foreground process name in a local plaintext log, including password fields. This is the
  keylogger experiment and must be explained before consent.
- Their data is used only for this test and is **deleted at the end** (say the date).
- They do **nothing special**. They just work normally. It works in every program.
- If somebody else uses their laptop, they **Pause** first (otherwise both V1 and V3 learn the wrong person).

### Step 5.2 Prepare three things for each person
1. `KeySDetc-agent.zip` (from Step 3.7)
2. Their own code: `P1`, `P2`, `P3` ... Write down who got which code, **only for yourself**.
3. A one-time install code. On the server, run `./keysdetc.sh invite P2` with their own code. Make one for each laptop. It works once and expires after 7 days.

### Step 5.3 On each laptop: let Windows allow it
This is the same as Step 4.1:
1. Open **PowerShell** and run:
   `New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\Programs\KeySDetc"`
   `New-Item -ItemType Directory -Force C:\KeySDetc-agent`
2. Open **Windows Security** > **Virus & threat protection** > **Manage settings** > scroll down to **Exclusions** >
   **Add or remove exclusions** > **Add an exclusion** > **Folder**.
3. Type `%LOCALAPPDATA%\Programs\KeySDetc` in the address bar, press Enter, click **Select Folder**.
4. Add one more folder exclusion: `C:\KeySDetc-agent`.

### Step 5.4 On each laptop: unzip and install
In **PowerShell** (this assumes the zip is in the Downloads folder):
```powershell
cd $env:USERPROFILE\Downloads
Unblock-File .\KeySDetc-agent.zip
Expand-Archive .\KeySDetc-agent.zip -DestinationPath C:\KeySDetc-agent -Force
cd C:\KeySDetc-agent\KeySDetc
notepad agent.yaml
```
In Notepad, replace the line that starts with `enrollment_code` with the line that `invite` printed. Save, close, and run:
```powershell
.\install.cmd
```
Then:
1. If Windows says **"Windows protected your PC"**: **More info** > **Run anyway**.
2. The **KeySDetc - consent** window opens. In "Your employee ID", **delete what is there and type their code** (like `P2`).
   Tick the box and click **I agree**.
3. A visible KeySDetc application icon appears near the clock (click the little `^` if you do not
   see it). The tooltip/menu reports the state; the icon is not color-coded.

### Step 5.5 Check that the server sees them (5 minutes later)
Let them type a little (an email, a chat message). Wait 5 minutes. Then on the server (Step 2.1):
```bash
./keysdetc.sh users
```
Their code (like `P2`) should be listed, with `keys today` above 0. If they are not listed, see Part 9.

### Step 5.6 What to tell them before you leave
- **Pause / resume** (right-click the KeySDetc icon) whenever they want privacy or someone else uses the laptop.
- **Delete my data** (right-click the icon) removes everything about them.
- Connect to the **office Wi-Fi at least once a day**, so the data can be sent.

---

## Part 6. Every day for 7 to 10 days: the 2-minute check

Log in to the server (Step 2.1) and run:
```bash
./keysdetc.sh status
./keysdetc.sh users
```
`status` should say `server: running` and `database: running`. If not: `./keysdetc.sh start`.

`users` prints a small block per person, like this:
```
P1
   started 2026-11-12 (today is day 4), typed on 3 different days
   keys today 1850, total 6120
   READY: YES   (keys 6120 of 5000, days 3 of 3)
   last seen 2026-11-15 05:40, last data 2026-11-15 05:38  (UTC; Dhaka = +6h)
   by category: {'office': 2900, 'browser_other': 1700, 'ai_chat': 1520}
```
Look at:

| Part | Good | Bad, and what to do |
|---|---|---|
| `READY` | `YES`. It turns YES by itself when the person has **at least 5000 keys AND typed on at least 3 different days**. The numbers in brackets show how far they are. | Still `no` near the end: look at the brackets. Too few keys = they need to type more. Too few days = keep the pilot running a few more days. |
| `today is day N` | how many days since this person's first typing (day 1 = their first day). After 7 days it says `day 7` or more. | |
| `last seen` | today, within the last few hours | Old = the laptop is off, asleep, away from the Wi-Fi, or the supervisor is not running. Ask them to check the KeySDetc icon. |
| `last data` | today | Old but `last seen` is new = they have not typed much, or paused. |
| `keys today` | 1000 or more on a working day | Near 0 = paused or not working today. |
| `by category` | grows in at least 3 or 4 categories | Only one category = they only use one program (fine for some people) or the rules in `categories.yaml` do not match your CBS or tools. |

Times are in UTC (Dhaka = UTC + 6 hours).

When everyone shows `READY: YES` and it is day 7 or later, the collection is complete.

---

## Part 7. While the pilot runs

The data collects itself. The remaining work is the live model, a common V1/V2/V3 evaluation report,
and the dashboard/live demo. Phase 3's feature extraction and Manhattan baseline already exist.

Come back to this chat and say **"go"** for Phase 3. The sooner the better, because I want to run it on real data from day 3 and find problems early.

Also this week:
- **Back up** the database every few days (Part 8, Step 8.1).
- Tell everyone what day it ends.

---

## Part 8. At the end of the 7 to 10 days

### Step 8.1 Back up the data
On the server (Step 2.1):
```bash
./keysdetc.sh backup
```
It saves a file in `~/keysdetc/backups` and prints its name. Only the `hr` account can read it. Keep it private:
it contains everyone's timing data. To copy it to your Mac, run this **in a Terminal on the Mac** (not on the server):
```bash
scp "hr@172.17.231.72:keysdetc/backups/*" ~/Desktop/
```

### Step 8.2 Let the last data arrive
Ask everyone to keep their laptops on the office Wi-Fi for a few hours. Check Part 6 once more: every `last_data_at` should be recent.

### Step 8.3 Evaluation and demo
Come back to me: I run the evaluation (Phase 5) on the saved data, and we rehearse the live demo (Phase 6) where "person B types on A's laptop" and
the risk rises.

### Step 8.4 Clean up (do what the consent said)
On each person's laptop (they can do it themselves): open the folder `%LOCALAPPDATA%\Programs\KeySDetc` and double-click **uninstall.cmd**.
Or, in PowerShell:
```powershell
powershell -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\Programs\KeySDetc\uninstall.ps1"
```
This removes the program, the start-at-login entry, and their local data, and asks the server to delete their data too.
For anyone who did not do it, delete on the server:
```bash
./keysdetc.sh delete P1
```
(Replace `P1`. Repeat for each person.) Keep only the **final report and results**, not the raw data, unless the people agreed in advance to something else.

When the pilot is completely finished and you have the report, remove everything from the company server:
```bash
./keysdetc.sh remove
cd ~ && rm -rf ~/keysdetc
```
Also delete any backup files you copied to your Mac. After this, nothing of the pilot is left on the server.

---

## Part 9. Problems and fixes

| Problem | What to try |
|---|---|
| **A laptop cannot reach the server** (Step 2.3 fails) | 1) Is the laptop on the main office Wi-Fi, not "Guest"? 2) On the server, `./keysdetc.sh status`: is the server running? Did you do Step 2.2 (`stop` then `start`)? 3) The server's firewall: see Step 2.3 (the two `sudo firewall-cmd` lines for your coworker). 4) Still failing: the Wi-Fi may keep laptops away from servers. Tell me, and I will add a "save to file" option to the agent. |
| `./keysdetc.sh status` says `server: NOT running` | `./keysdetc.sh start`. If it fails, `./keysdetc.sh logs` and send me the last lines. |
| `status` shows `/ free` below about 500M | That is the server's main disk, used by the **other** projects (ours is on `/home`). Tell your coworker; it is not caused by KeySDetc, but the whole server can fail when it is full. |
| **SmartScreen: "Windows protected your PC"** | More info > Run anyway. |
| **Defender removed something** | Windows Security > Protection history > the item > Actions > **Allow on device** / Restore. Then add the exclusions in Step 4.1 and extract the zip again. |
| No KeySDetc icon on a laptop | Click the little `^` near the clock. Or run `keysdetc-keys.exe --status` from `%LOCALAPPDATA%\Programs\KeySDetc`; start it with `keysdetc-keys.exe --supervisor` if needed. |
| Consent window did not open | It only opens the first time. If they pressed "No, thanks", run the `install.ps1` command again. |
| Agent is running but the person never appears in `./keysdetc.sh users` | Run `keysdetc-keys.exe --status` and inspect `%LOCALAPPDATA%\KeySDetc\agent.log`. A connection error means the laptop cannot reach the server. A **403** error means the install code is wrong, already used or expired, or the employee ID is wrong. Fix `agent.yaml`, stop the supervisor and start it again. An SSL or certificate error means `cert.pem` is missing from the install folder. |
| Typing feels slow or laggy | Tell me immediately, with the laptop model. Press Pause meanwhile. |
| A forgotten admin key | It is in `deploy/hr-server/.env` on your Mac and in `~/keysdetc/.env` on the server. |
| A lost install code | Codes are shown once. Run `./keysdetc.sh invite P2` again. The new code replaces the old one. |
| Want to see what is stored | V1: run `python -m keysdetc.agent dump` from the source environment. V3: open `%LOCALAPPDATA%\KeySDetc\keystrokes.log`; it is plaintext by design and may contain sensitive text. |

---

## Part 10. Things I still owe you

1. **A consent form** for each person to sign (paper or message).
2. **Phase 4** live detector/model integration, **Phase 5** common report, and **Phase 6** dashboard/live demo.
3. **Fixes** from the installed supervisor acceptance test in Part 4.
4. The **CBS window title** for the `cbs` category. Open `categories.yaml` in the package and replace `core banking|CBS` with a word that appears in the title bar of your real CBS window. (If people do not use the CBS during the test, their `cbs` category will stay empty. That is expected. The report will say so.)
5. If the office Wi-Fi cannot reach the server: a "save to file" export on the agent.

---

## Part 11. Install a new version (only when I tell you the program changed)

Changes to the **server** do not need this: I install those on the server myself, and the laptops keep working.
You only need Part 11 when I say **"the agent changed, rebuild"**.

### Step 11.1 Make a new source zip on your Mac
First delete the old `KeySDetc-source.zip` from your Desktop. Then do Step 3.1 again (same command).

### Step 11.2 Build again on the Windows PC
1. On the Windows PC, **delete the old project folder** (for example `C:\KeySDetc`) and the old `KeySDetc-source.zip`.
2. Do Steps 3.3, 3.4, 3.5, 3.6 and 3.7 again, exactly as before.
   (The build downloads its libraries again, so it takes the full 5 to 15 minutes.)
3. You now have a new `KeySDetc-agent.zip`.

### Step 11.3 Install the new version on each laptop
The Defender exclusions from Step 5.3 are still there, so you skip that step.
In **PowerShell** (this assumes the new zip is in the Downloads folder):
```powershell
Remove-Item -Recurse -Force C:\KeySDetc-agent
cd $env:USERPROFILE\Downloads
Unblock-File .\KeySDetc-agent.zip
Expand-Archive .\KeySDetc-agent.zip -DestinationPath C:\KeySDetc-agent -Force
cd C:\KeySDetc-agent\KeySDetc
.\install.cmd
```
`install.cmd` stops the old version, puts the new one in place, and starts it.
- The person's code (`P2` ...) and their data **are kept**. The consent window does **not** open again, and no new install code is needed.
- If Windows says "Windows protected your PC": **More info** > **Run anyway**.
- The KeySDetc application icon comes back near the clock.

### Step 11.4 Check
5 minutes later, on the server: `./keysdetc.sh users`. That person's `last seen` should be a few minutes ago,
and their `total` continues from where it was (it does **not** start again from 0).

---

## Part 12. Check how well the detection works

Run this any time. It only **reads** the data. It changes nothing and deletes nothing.

### Step 12.1 Run it
Log in to the server (Step 2.1), then:
```bash
./keysdetc.sh analyze
```
It prints two parts. It takes about half a minute.

### Step 12.2 Read the first part: how much data
```
person             windows  days  cats
1210                    66     8     3
```
- **windows** = how many pieces of typing it could study. More is better.
- **days** = how many different days that person typed on.
- **cats** = how many kinds of programs (office, browser, chat...).
- `<- too few days to test on` means that person typed on too few days to be tested yet.

Also look at the line `by layout:`. If it says only `en=...`, **nobody has typed Bangla**.

### Step 12.3 Read the second part: can it tell people apart
```
pooled EER 14.8%
```
**EER** is the mistake rate. It is the single number that matters.

| EER | What it means |
|---|---|
| 50% | Useless. The same as guessing. |
| 20–30% | Wrong 1 time in 4. Not usable. |
| 10–15% | Getting somewhere, but still too many mistakes. |
| **under 8%** | **Good. This is the target.** |
| 0% | Perfect, but if it says 0% with only a few windows, it is an accident, not a success. |

Ignore a person's EER if their `test` column is below about 10. Too few pieces of
typing to judge.

### Step 12.4 What to do about the number
- The number only improves with **more people** and **more days**. Nothing else you do
  changes it.
- If `analyze` says the same thing week after week, check Part 6: people have probably
  stopped sending data.

---

## Part 13. The impostor test

Person B types on person A's unlocked laptop for 10 minutes. Then you run one command.

### Before the first session
Check the owner shows `READY: YES`:
```bash
./keysdetc.sh users
```
Ready now: `touhidur.rahman`, `1210`, `USER`, `saim.selim`, `bibi.mariom`,
`saruatul.hoque`. Not `tahir.zaman`.

### Each session
1. A leaves the laptop unlocked. B sits down and does 10 minutes of real work.
2. Wait 5 minutes for the upload.
3. On the server, one command (`P1` = whose laptop, `P4` = who typed):

```bash
./keysdetc.sh took P1 P4
```

That is it. It takes everything that arrived from P1 in the last 20 minutes, keeps it
out of P1's training, and stores it as a labelled attack. No times to write down, and
a wrong clock on the laptop does not matter: the selection uses the server's record of
when the data arrived.

It replies with what it marked:
```
P4 typed on P1's laptop, in the last 20 minutes
marked 7 burst(s), 834 keystrokes
```
A 10-minute session should give roughly 300–3000 keystrokes. If it says
`NOTHING FOUND`, the laptop has not uploaded yet: wait and run `./keysdetc.sh took P1 P4 30`.

Repeat with **10–12 different pairs**.

### Other commands
```bash
./keysdetc.sh took-check P1 P4          # see what it would do, change nothing
./keysdetc.sh took P1 P4 45             # look back 45 minutes instead of 20
./keysdetc.sh takeovers                 # list everything recorded
venv/bin/keysdetc-analyze takeover --undo 3    # remove session 3
```

### Why the command is needed
B's typing is saved under A's name; the server cannot tell. Without this command it
would be learned as A's own typing, which both corrupts A's model and destroys the test.

---

## Quick reference

| I want to... | Where | Command |
|---|---|---|
| Log in to the server | Mac Terminal | `ssh hr@172.17.231.72`, then `cd ~/keysdetc` |
| Is everything running? | server, in `~/keysdetc` | `./keysdetc.sh status` |
| Start / stop the server | same | `./keysdetc.sh start` / `./keysdetc.sh stop` |
| See everyone's status | same | `./keysdetc.sh users` |
| Connect a new laptop | same | `./keysdetc.sh invite P2` |
| Back up the data | same | `./keysdetc.sh backup` |
| Remove one person's data | same | `./keysdetc.sh delete P1` |
| See how well detection works | same | `./keysdetc.sh analyze` |
| Record an impostor test | same | `./keysdetc.sh took P1 P4` |
| Freeze results for the paper | same | `./keysdetc.sh snapshot NAME` |
| Check from any laptop on the Wi-Fi | browser | `https://172.17.231.72:8450/v1/health` |
| See the running supervisor | the laptop, PowerShell in the install folder | `.\keysdetc-keys.exe --status` |
| See V1 buffered data | source environment | `python -m keysdetc.agent dump` |
| See V3 collected text | the laptop | `%LOCALAPPDATA%\KeySDetc\keystrokes.log` |
