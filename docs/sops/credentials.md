# SOP: Look after the Copernicus account and the InfluxDB token

Who: Data officer
Time: Create and store: 20 minutes. Change a password or token: 10 minutes. After an exposure: 30 minutes.

## Purpose

Keep every password and token the tool needs in one private file, outside the configuration and outside the repository, create them,
change them, and know what to do if one is seen by someone who should not see it.

## When to use it

- You want the four Copernicus products (`currents_sea_level`, `waves`, `chlorophyll_copernicus`, `sst_ostia`).
- You write to or read from InfluxDB ([Integrate with the ship's systems](integrate-with-ship-systems.md)).
- A password changed, expired, or was typed somewhere it should not have been.

The six other products (sea ice, MUR sea surface temperature, VIIRS chlorophyll, Argo, Argo BGC, drifters) need no account. If you
use only those, you do not need this SOP.

## Before you start

The rules, in one table:

| Where | Secrets allowed? |
|---|---|
| The account file (`accounts.env_file`, for example `~/.free_underway_data.env`), mode 600 | **Yes. Only here.** |
| The configuration file (`~/free_underway_data.yaml`) | **No.** It holds only the *name* of a variable (`token_env: INFLUX_TOKEN`) and the path of the account file |
| The repository, the log, e-mail, a shared drive, a chat message, the handover notes | **Never** |
| The command line (`export X=password`, `--password`) | **Never**: it stays in the shell history |

What the tool does with the file, from reading the code and from testing:

- It reads the file at the start of every run (so a change takes effect at the next run; nothing needs restarting).
- It loads only lines whose names start with `COPERNICUSMARINE_`, `EARTHDATA_` or `INFLUX_TOKEN` (or the name you gave as `token_env` for
  the output). Other lines are ignored.
- A variable that is **already set in the environment wins** over the file.
- It never prints a value. `check` says only that the variables are **not set**, never what they are (tested: the wrong password used
  in the tests below appears nowhere in any output).
- It does not check the file's permissions. You must.
- **A file that does not exist, or a path with a typing mistake, is ignored without a message.** The only sign is the Copernicus
  line in `check` (step 6). Tested.
- **A key such as `password: ...` written under `accounts:` in the configuration file is refused** (tested): every command stops with
  `configuration error:` (exit 2) and
  `- accounts.password: credentials never go in this file; put them in the file named by accounts.env_file (see docs/sops/credentials.md)`.
  The same is said for `passwd`, `secret`, `token`, `username`, `user`, `api_key` and `apikey`. The value is not printed. Never write one
  there: put it in the account file. Any other unknown key under `accounts:` is refused too (`- accounts.env_fil is not a known setting (known: env_file)`),
  so a mistyped `env_file` **name** is caught; only a mistyped file **path** is still silent.

The Copernicus account is free and **personal**: it is made in one person's name with their own e-mail, under Copernicus Marine's
own terms. Do not share it between people or ships, and do not put it on a shared drive ([Terms of use](../terms.md)).

## Steps

### Create the Copernicus account (not tested here)

1. On any computer with a browser, open `https://data.marine.copernicus.eu/register` and follow the page. Use your own e-mail address.
   **Not tested here:** the site was not visited, so this step is written from the project's quick start; the page may differ. If it
   does, follow the page, and tell the maintainers what is different.

2. Write the user name and the password down on paper, or in the ship's password manager, not in a file on a shared computer.

### Store it so the tool can use it

3. Make the account file. Open it in `nano` and type two lines with your own user name and password:

   ```bash
   nano ~/.free_underway_data.env
   ```

   ```
   COPERNICUSMARINE_SERVICE_USERNAME=your_user_name
   COPERNICUSMARINE_SERVICE_PASSWORD=your_password
   ```

   Save with Ctrl+O, Enter, Ctrl+X. No spaces around the `=`. Quotes round the value are allowed and are removed.

4. Make the file private, and check:

   ```bash
   chmod 600 ~/.free_underway_data.env
   ls -l ~/.free_underway_data.env
   ```

   ```
   -rw------- 1 ops ops 98 Nov 29 07:00 /home/ops/.free_underway_data.env
   ```

   The first column must read `-rw-------`: only you can read it. The job must run as the user who owns the file.

   The same care applies to the **configuration file**, for a different reason. If it has `voyage.source: command`, its string is run through the
   shell (`shell=True`) as the job's user at every run (30-second limit; [Adapters](../adapters.md)), so anyone who can write to the configuration file can run
   commands as that user, and so as someone who can read the account file. The configuration file need not be secret (it holds no
   password), but it must not be writable by anyone else: `chmod go-w ~/free_underway_data.yaml`.

5. Point the configuration at it (`nano ~/free_underway_data.yaml`):

   ```
   accounts:
     env_file: ~/.free_underway_data.env
   ```

6. Check that the tool finds it:

   ```bash
   ~/fud-venv/bin/free-underway-data check --config ~/free_underway_data.yaml
   ```

   With a Copernicus product in `products:` and the file found, the last line says the account was tried:

   ```
     copernicus: account accepted
   ```

   `check` asks Copernicus Marine whether it accepts the username and password (it stores nothing). A line that says the account was
   `REFUSED` means the username or password in the file is wrong. A line that says `could not check the account` means the server
   did not answer (a slow ship link, a busy server): run `check` again before worrying. If the file was not found or does not have the names:

   ```
     copernicus: COPERNICUSMARINE_SERVICE_USERNAME / _PASSWORD are not set (see accounts.env_file)
   ```

   That line was produced here with `env_file: ~/no_such_file.env`. Check the path with `ls -l` and the names with
   `grep -c COPERNICUSMARINE ~/.free_underway_data.env` (it should print `2`).

7. Try one Copernicus product for real, writing nothing:

   ```bash
   ~/fud-venv/bin/free-underway-data run --config ~/free_underway_data.yaml --dry-run --products waves
   ```

   A working account ends with `waves ok: 1 row(s)` (**not seen here**: no real account). A wrong user name or password ends:

   ```
   free-underway-data MYVOYAGE01: waves error: cmems_mod_glo_wav_anfc_0.083deg_PT3H-i: InvalidUsernameOrPassword: Learn how to recover your credentials at: https://help.marine.copernicus.eu/en/articles/4444552-i-forgot-my-username-or-my-password-what-should-i-do; downloaded 0 KB (not counting the Copernicus tool)
   ```

   (Seen here with invented details. The message does not contain the password.)

### Change the Copernicus password

8. Change it on the Copernicus site (not tested here), then edit `~/.free_underway_data.env` and change the `PASSWORD` line, then repeat step 7.
   The next scheduled run uses the new one. A password that was changed on the site but not in the file makes every run say
   `InvalidUsernameOrPassword` for the Copernicus products only; the other products carry on.

### The InfluxDB token (only if you use InfluxDB)

9. In InfluxDB's own web page make a token (**not tested here**: no real InfluxDB). Give it the least it needs:

   | The token is for | Permission it needs |
   |---|---|
   | Writing the satellite rows (`output.influx`) | Write on the one bucket (`satellite_context` by default) |
   | Reading the ship's position (`position.source: influx`) | Read on the one bucket that holds the position |

   One token with both is allowed but gives more than needed; use two where you can. Add the token to the account file:

   ```
   INFLUX_TOKEN=the_token_text
   ```

   The default variable name is `INFLUX_TOKEN` and it is what the configuration's `token_env` names. For a second token (the position
   reader) choose a name that starts with `INFLUX_TOKEN` (for example `INFLUX_TOKEN_READ`), because only names that start with the
   listed prefixes are loaded from the file for the position adapter (from the code; not tested with a real server).

10. Check with one real run, and read the summary line.

    ```bash
    ~/fud-venv/bin/free-underway-data run --config ~/free_underway_data.yaml
    ```

    `influx ok: 2013 point(s)` means it wrote (tested against a stand-in server). **If the word `influx` is missing from the line**, the token
    variable is empty or not found, and the tool skipped InfluxDB without saying so (tested). `influx error: ... HTTP 401 ...` means the
    server refused the token; the message does not show the token (tested).

11. To change the token: make a new one in InfluxDB, replace the line in the file, run once as in step 10, then **delete the old token
    in InfluxDB** so it stops working.

### If a secret was exposed

12. Treat it as exposed if it was typed into the configuration, a log, an e-mail, a chat, a shared drive, the shell history, a screenshot,
    or a copy of the account file went somewhere shared. Do these in order:

    1. Change it at its source now (the Copernicus site, or InfluxDB), so the exposed one stops working. This is the step that matters.
    2. Put the new one in the account file (steps 3 and 8 or 11).
    3. Remove the exposed copy where you can (edit the file, delete the message). Do not rely on this: it is only tidying.
    4. Look in the configuration for anything that looks like a secret; it should show only variable *names*:

       ```bash
       grep -n -i -E "password|token|secret" ~/free_underway_data.yaml
       ```

       ```
       37:    token_env: INFLUX_TOKEN
       ```

       Only `token_env: ...` lines (names, not secrets) are acceptable.
    5. Tell the person responsible for the account (the Copernicus account is personal to whoever created it), and write a line in the
       handover notes: what was exposed, where, when you changed it. Do not write the secret in the notes.

## How to check it worked

- [ ] `ls -l` of the account file starts with `-rw-------`.
- [ ] `check` ends `copernicus: account accepted` when a Copernicus product is enabled.
- [ ] `run --dry-run --products waves` ends `waves ok: ...` (or the product you use).
- [ ] If InfluxDB is used: the summary line has `influx ok:`.
- [ ] `grep -n -i -E "password|token|secret" ~/free_underway_data.yaml` shows only `token_env` lines.

## If it goes wrong

| What you see | What to do | Where to look |
|---|---|---|
| `copernicus: the account was REFUSED ...` | Copernicus Marine does not accept the username and password in the file. | Log in at the Copernicus Marine website with the same pair; reset the password there if needed, then fix the file. |
| `copernicus: ... are not set (see accounts.env_file)` | The file was not found (path), or the names are wrong (`COPERNICUSMARINE_SERVICE_USERNAME` and `COPERNICUSMARINE_SERVICE_PASSWORD`, exactly). | `ls -l`, `grep -c COPERNICUSMARINE` |
| `InvalidUsernameOrPassword` | Wrong details, or the account is not active. Log in to the site in a browser. | the account page |
| Works when you run it by hand, fails from cron | The job runs as another user, or the file's owner is another user, or `~` in a path (use a full path). | `ls -l`, `crontab -l` |
| The `influx` word is missing from the summary line | The token variable is empty or the file was not found. | the account file, `token_env` in the configuration |
| `influx backfill failed: the InfluxDB token variable INFLUX_TOKEN is not set` | The same, for `backfill`. | the account file |
| `influx error: ... HTTP 401` | The server refused the token. | InfluxDB's token page |
| You are not sure whether a secret is in a file you are about to send or publish | Do not send it. Open it and look; use the `grep` in step 12. | the file |
