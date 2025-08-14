# CFB Google Sheets Game Picker

This Python project fetches a configurable set of college football games each week from the collegefootballdata API and writes the game info (opponents, game time, network, spread) into a Google Sheet. The sheet is formatted for any number of people to make picks for each game, as set in the configuration file.

## Features
- Pulls a configurable set of games each week from the collegefootballdata API
- Adds game info (opponents, time, spread) to a Google Sheet
- Sheet formatted for any number of people to make picks per game (set in `config/config.yml`)


## Google Sheets API Setup
- Follow the [Google Sheets API Python Quickstart](https://developers.google.com/sheets/api/quickstart/python) to enable the API and download your `credentials.json` file.
- Place `credentials.json` in the project root.

## Configuration
### Python Virtual Environment (Recommended)
It is recommended to use a Python virtual environment to manage dependencies:

1. Create and activate a virtual environment:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

### Configuration
- Edit `config/config.yml` to set your Google Sheet ID, owner email, and player names.


### Running the Scripts

#### 1. Generate/Update Weekly Game Sheet
Run `main.py` to create or update the Google Sheet for a given week:
```bash
python main.py --week <WEEK_NUMBER> --year <YEAR>
```
Options:
- `--week` (required): Week number (e.g. `1`)
- `--year` (optional): Season year (defaults to current year)

#### 2. Update Game Results
Run `game_results.py` to update game results and covered status:
```bash
python game_results.py --week <WEEK_NUMBER> --year <YEAR>
```
Options:
- `--week` (required): Week number
- `--year` (optional): Season year

#### 3. Lock/Unlock Player Picks for a Date
Run `lock_today_player_picks.py` to lock or unlock player pick cells for a specific date:
```bash
python lock_today_player_picks.py --date <MMDD> --week <WEEK_NUMBER> [--unlock]
```
Options:
- `--date` (required): Date in MMDD format (e.g. `0831`)
- `--week` (required): Week number
- `--unlock` (optional): If provided, unlocks the cells instead of locking them

## License
MIT
