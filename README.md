# CFB Google Sheets Game Picker

This Python project fetches the top 20 college football games each week from the collegefootballdata API and writes the game info (opponents, game time, network, spread) into a Google Sheet. The sheet is formatted for up to 15 people to make picks for each game.

## Features
- Pulls top 20 games each week from the collegefootballdata API
- Adds game info (opponents, time, network, spread) to a Google Sheet
- Sheet formatted for up to 15 people to make picks per game

## Setup
1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Set up Google Sheets API credentials (see below).
3. Run the script:
   ```bash
   python main.py
   ```

## Google Sheets API Setup
- Follow the [Google Sheets API Python Quickstart](https://developers.google.com/sheets/api/quickstart/python) to enable the API and download your `credentials.json` file.
- Place `credentials.json` in the project root.

## Configuration
- Edit `main.py` to set your desired week and sheet ID.

## License
MIT
