import os
import json
from datetime import datetime
import requests
import time
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
import yaml

# CONFIGURATION
SHEET_ID = ''  # Replace with your Google Sheet ID
MAX_PEOPLE = 10  # Default max number of players
SCOPES = [
    'https://www.googleapis.com/auth/spreadsheets'
]
CREDENTIALS_FILE = 'credentials.json'  # Place your credentials.json in the project root

# Function to load config values from config/config.yml
def load_config():
    config_path = os.path.join(os.path.dirname(__file__), "config", "config.yml")
    with open(config_path, "r") as f:
        return yaml.safe_load(f)

def get_credentials():
    creds = None
    if os.path.exists("token.json"):
        creds = Credentials.from_authorized_user_file("token.json", SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open("token.json", "w") as token:
            token.write(creds.to_json())
    return creds


def get_game_results(games):
    """
    Accepts a list of games and returns a dict mapping gameId to
    {homeTeam, homePoints, awayTeam, awayPoints} for games with final scores.
    """
    results = {}
    for g in games:
        # Only include games with scores
        if g.get('homePoints') is not None and g.get('awayPoints') is not None:
            results[g.get('id')] = {
                'homeTeam': g.get('homeTeam', ''),
                'homePoints': g.get('homePoints', ''),
                'awayTeam': g.get('awayTeam', ''),
                'awayPoints': g.get('awayPoints', '')
            }
    return results
def update_results_in_sheet(week, year=None, classification="fbs"):
    player_names = config.get("player_names", [])
    MAX_PEOPLE = len(player_names)
    creds = get_credentials()
    try:
        service = build("sheets", "v4", credentials=creds)
        sheet = service.spreadsheets()
        # Fetch games once for both results and mapping
        if os.getenv("USE_TEST_DATA") == "1":
            with open("games_test.json") as f:
                games = json.load(f)
        else:
            print("calling CFB API...")
            api_key = os.getenv('CFB_API_KEY')
            url = (
                f'https://api.collegefootballdata.com/games'
                f'?year={year or datetime.now().year}'
                f'&week={week}'
                f'&seasonType=regular'
                f'&classification={classification}'
            )
            headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
            resp = requests.get(url, headers=headers)
            resp.raise_for_status()
            games = resp.json()
        results = get_game_results(games)

        # Get the correct sheet for this week
        week_title = f"Week {week}"
        spreadsheet = service.spreadsheets().get(spreadsheetId=SHEET_ID).execute()
        #time.sleep(1)
        sheet_id = None
        for s in spreadsheet.get('sheets', []):
            if s.get('properties', {}).get('title') == week_title:
                sheet_id = s['properties']['sheetId']
                # print(sheet_id)
                break
        if sheet_id is None:
            print(f"Sheet for {week_title} does not exist. Please create it first using main.py.")
            return

        # Get sheet data and find all 'Result' rows (for each section)
        range_str = f"'{week_title}'!A1:Z100"
        sheet_data = sheet.values().get(
            spreadsheetId=SHEET_ID,
            range=range_str
        ).execute().get('values', [])
        result_row_idxs = []
        for i, row in enumerate(sheet_data):
            if row and row[0].strip().lower() == 'result':
                result_row_idxs.append(i)

        if not result_row_idxs:
            print("Could not find any 'Result' row in sheet.")
            return

        # For each section, update the results row to match the columns
        # --- BATCHED VALUE UPDATES AND FORMATTING ---
        value_updates = []
        batch_requests = []
        max_player_rows = MAX_PEOPLE
        def col_letter(n):
            result = ''
            while n > 0:
                n, rem = divmod(n-1, 26)
                result = chr(65 + rem) + result
            return result
        for result_row_idx in result_row_idxs:
            # print(f"\n--- Section starting at result_row_idx={result_row_idx} ---")
            label_row = sheet_data[result_row_idx-6] if result_row_idx >= 6 else sheet_data[0]
            num_games = len(label_row) - 1
            # print(f"label_row: {label_row}")
            # print(f"num_games: {num_games}")
            away_row = sheet_data[result_row_idx-5] if result_row_idx >= 5 else ['']
            home_row = sheet_data[result_row_idx-4] if result_row_idx >= 4 else ['']
            # print(f"away_row: {away_row}")
            # print(f"home_row: {home_row}")
            results_row = []
            covered_row = []
            columns_with_results = []
            for col in range(1, num_games+1):
                away = away_row[col] if col < len(away_row) else ''
                home = home_row[col] if col < len(home_row) else ''
                # print(f"col={col}, away={away}, home={home}")
                match = None
                for res in results.values():
                    # print(res)
                    if res['homeTeam'] == home and res['awayTeam'] == away:
                        match = res
                        break
                if match:
                    columns_with_results.append(col)
                    nbsp = '\u00A0'
                    result_str = f"{match['homeTeam']}{nbsp}{match['homePoints']}\n{match['awayTeam']}{nbsp}{match['awayPoints']}"
                    # print(f"  result_str: {result_str}")
                    spread_row_idx = result_row_idx - 1
                    spread_val = None
                    spread_cell = None
                    if 0 <= spread_row_idx < len(sheet_data):
                        spread_row = sheet_data[spread_row_idx]
                        # print(f"  spread_row: {spread_row}")
                        if col < len(spread_row):
                            spread_cell = spread_row[col]
                            try:
                                spread_val = float(spread_cell)
                            except Exception:
                                spread_val = None
                    home_points = match['homePoints']
                    away_points = match['awayPoints']
                    home_team = match['homeTeam']
                    away_team = match['awayTeam']
                    if spread_val is not None and home_points != '' and away_points != '':
                        try:
                            home_points_val = float(home_points)
                            away_points_val = float(away_points)
                            margin = home_points_val - away_points_val
                            # print(f"    margin={margin}, spread_val={spread_val}")
                            if spread_val < 0:
                                covered = home_team if margin > abs(spread_val) else away_team
                            elif spread_val > 0:
                                covered = away_team if (away_points_val - home_points_val) > spread_val else home_team
                            else:
                                covered = home_team if margin > 0 else away_team if margin < 0 else ''
                        except Exception:
                            print(f"    Exception in coverage calc for {home_team} vs {away_team}")
                            covered = ''
                    else:
                        covered = ''
                else:
                    result_str = ''
                    covered = ''
                # print(f"  covered: {covered}")
                results_row.append(result_str)
                covered_row.append(covered)
            # print(f"results_row: {results_row}")
            # print(f"covered_row: {covered_row}")
            start_col = 2
            end_col = start_col + num_games - 1
            start_letter = col_letter(start_col)
            end_letter = col_letter(end_col)
            # Batch results and covered row updates
            value_updates.append({
                "range": f"'{week_title}'!{start_letter}{result_row_idx+1}:{end_letter}{result_row_idx+1}",
                "values": [results_row]
            })
            value_updates.append({
                "range": f"'{week_title}'!{start_letter}{result_row_idx+2}:{end_letter}{result_row_idx+2}",
                "values": [covered_row]
            })
            # Subtotal header
            covered_row_idx = result_row_idx + 1
            first_player_row = covered_row_idx + 1
            subtotal_col = end_col  # Fix: subtotal column should be immediately after last game column
            header_row_idx = first_player_row - 1
            if header_row_idx < len(sheet_data):
                header_row = sheet_data[header_row_idx]
                if len(header_row) <= subtotal_col:
                    header_row += [''] * (subtotal_col - len(header_row) + 1)
                value_updates.append({
                    "range": f"'{week_title}'!{col_letter(subtotal_col+1)}{header_row_idx+1}",
                    "values": [["Subtotal"]]
                })
            # Subtotal formulas and coloring
            start_idx = start_col - 1
            end_idx = start_idx + num_games
            # Only color and subtotal for actual player rows (not empty, not header, and not below the last player)
            # Find all valid player rows for this section
            valid_player_rows = []
            for player_row_idx in range(first_player_row, first_player_row + max_player_rows):
                if player_row_idx >= len(sheet_data):
                    break
                player_row = sheet_data[player_row_idx]
                if not player_row or player_row[0].strip().lower() in ['date', 'away', 'home', 'line', 'time', 'result', 'spread', 'covered']:
                    continue
                # Only include rows with a non-empty player name
                if player_row[0].strip() == '':
                    continue
                valid_player_rows.append(player_row_idx)
            for player_row_idx in valid_player_rows:
                player_row = sheet_data[player_row_idx]
                # Subtotal formula
                start_game_col_letter = col_letter(start_col)
                end_game_col_letter = col_letter(end_col)
                subtotal_cell = f"{col_letter(subtotal_col+1)}{player_row_idx+1}"
                picks_range = f"{start_game_col_letter}{player_row_idx+1}:{end_game_col_letter}{player_row_idx+1}"
                covered_range = f"{start_game_col_letter}{covered_row_idx+1}:{end_game_col_letter}{covered_row_idx+1}"
                formula = f"=SUMPRODUCT(({picks_range}<>\"\")*({picks_range}={covered_range}))"
                value_updates.append({
                    "range": f"'{week_title}'!{subtotal_cell}",
                    "values": [[formula]]
                })
                # Color picks
                for col in range(start_idx, end_idx):
                    sheet_col_index = col - start_idx + 1
                    if sheet_col_index not in columns_with_results:
                        continue
                    pick = player_row[col] if col < len(player_row) else ''
                    covered = covered_row[col - start_idx] if (col - start_idx) < len(covered_row) else ''
                    if pick.strip() == '':
                        color = {"red": 1, "green": 0.5, "blue": 0.5}
                    elif pick.strip().lower() == covered.strip().lower():
                        color = {"red": 0.7, "green": 1, "blue": 0.7}
                    else:
                        color = {"red": 1, "green": 0.7, "blue": 0.7}
                    batch_requests.append({
                        "repeatCell": {
                            "range": {
                                "sheetId": sheet_id,
                                "startRowIndex": player_row_idx,
                                "endRowIndex": player_row_idx+1,
                                "startColumnIndex": col,
                                "endColumnIndex": col+1
                            },
                            "cell": {
                                "userEnteredFormat": {
                                    "backgroundColor": color
                                }
                            },
                            "fields": "userEnteredFormat.backgroundColor"
                        }
                    })
            # Results cell formatting and column resizing
            batch_requests.append({
                "repeatCell": {
                    "range": {
                        "sheetId": sheet_id,
                        "startRowIndex": result_row_idx,
                        "endRowIndex": result_row_idx+1,
                        "startColumnIndex": start_idx,
                        "endColumnIndex": end_idx
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "wrapStrategy": "WRAP"
                        }
                    },
                    "fields": "userEnteredFormat.wrapStrategy"
                }
            })
            batch_requests.append({
                "autoResizeDimensions": {
                    "dimensions": {
                        "sheetId": sheet_id,
                        "dimension": "COLUMNS",
                        "startIndex": start_idx,
                        "endIndex": end_idx
                    }
                }
            })
            batch_requests.append({
                "updateDimensionProperties": {
                    "range": {
                        "sheetId": sheet_id,
                        "dimension": "COLUMNS",
                        "startIndex": start_idx,
                        "endIndex": end_idx
                    },
                    "properties": {"pixelSize": 140},
                    "fields": "pixelSize"
                }
            })
        # --- END BATCHED SECTION ---
        # Send all value updates in one batch
        if value_updates:
            sheet.values().batchUpdate(
                spreadsheetId=SHEET_ID,
                body={"valueInputOption": "USER_ENTERED", "data": value_updates}
            ).execute()
        # Send all formatting/coloring in one batch
        if batch_requests:
            sheet.batchUpdate(
                spreadsheetId=SHEET_ID,
                body={"requests": batch_requests}
            ).execute()
        # Color player picks: green if correct, red if incorrect or empty
        # Only color rows that are actual player pick rows (not Line/Time/etc)
        for result_row_idx in result_row_idxs:
            # Find covered row (one below results)
            covered_row_idx = result_row_idx + 1
            covered_row = sheet_data[covered_row_idx] if covered_row_idx < len(sheet_data) else []
            label_row = sheet_data[result_row_idx-6] if result_row_idx >= 6 else sheet_data[0]
            num_games = len(label_row) - 1
            # Player rows: start after header rows (Date, Away, Home, Line, Time), before results
            # Header rows: Date, Away, Home, Line, Time (5 rows), then up to 15 player rows, then Results
            # Fix: The first player row is the first row after the header rows (Date, Away, Home, Line, Time)
            # Find the header rows by label, then start at the first non-header row before Results
            header_labels = ['date', 'away', 'home', 'line', 'time', 'result', 'spread', 'covered']
            # Find the first player row after the last header row (usually Time)
            # Scan from result_row_idx-6 up to result_row_idx-1, skip header rows
            player_rows = []
            for prow in range(result_row_idx-6, result_row_idx):
                if prow < 0 or prow >= len(sheet_data):
                    continue
                row = sheet_data[prow]
                if row and row[0].strip().lower() not in header_labels and any(cell.strip() for cell in row[1:num_games+1] if isinstance(cell, str)):
                    player_rows.append(prow)
            # Only color rows that are not empty and not header rows
            for prow in player_rows:
                if prow < 0 or prow >= len(sheet_data):
                    continue
                picks_row = sheet_data[prow]
                # Skip if this row is a header (e.g., 'Line', 'Time', etc)
                # Already filtered above
                color_requests = []
                for col in range(1, num_games+1):
                    pick = picks_row[col] if col < len(picks_row) else ''
                    covered = covered_row[col] if col < len(covered_row) else ''
                    pick_norm = pick.strip().lower() if pick else ''
                    covered_norm = covered.strip().lower() if covered else ''
                    if pick_norm == '' or pick_norm != covered_norm:
                        color = {"red": 1.0, "green": 0.4, "blue": 0.4}
                    else:
                        color = {"red": 0.6, "green": 0.9, "blue": 0.6}
                    color_requests.append({
                        "repeatCell": {
                            "range": {
                                "sheetId": sheet_id,
                                "startRowIndex": prow,
                                "endRowIndex": prow+1,
                                "startColumnIndex": col,
                                "endColumnIndex": col+1
                            },
                            "cell": {
                                "userEnteredFormat": {
                                    "backgroundColor": color
                                }
                            },
                            "fields": "userEnteredFormat.backgroundColor"
                        }
                    })
                if color_requests:
                    build("sheets", "v4", credentials=creds).spreadsheets().batchUpdate(
                        spreadsheetId=SHEET_ID,
                        body={"requests": color_requests}
                    ).execute()
                    #time.sleep(4)  # Avoid rate limits
        print(f"Updated results for week {week} in spreadsheet.")
        # After all sections, add or update the summary table below all games
        # Find the last row used in the sheet
        last_row = len(sheet_data)
        # Collect player names and their subtotal cell references for each section
        player_names = []
        section_subtotals = []
        for result_row_idx in result_row_idxs:
            covered_row_idx = result_row_idx + 1
            first_player_row = covered_row_idx + 1
            subtotal_col = end_col + 1  # Next column after last game (end_col is already correct)
            # Get player names and subtotal cell refs for this section
            section_players = []
            section_cells = []
            for player_row_idx in range(first_player_row, first_player_row + max_player_rows):
                if player_row_idx >= len(sheet_data):
                    break
                player_row = sheet_data[player_row_idx]
                if not player_row or player_row[0].strip().lower() in ['date', 'away', 'home', 'line', 'time', 'result', 'spread', 'covered']:
                    continue
                player_name = player_row[0]
                section_players.append(player_name)
                subtotal_cell = f"{col_letter(subtotal_col)}{player_row_idx+1}"
                cell_ref = f"'{week_title}'!{subtotal_cell}"
                section_cells.append(cell_ref)
            section_subtotals.append(section_cells)
            if not player_names:
                player_names = section_players
        # Find existing summary table (by header row)
        summary_header = ['Player', 'Total']
        # Search for summary header row in sheet_data
        summary_start_row = None
        for i, row in enumerate(sheet_data):
            if row[:len(summary_header)] == summary_header:
                summary_start_row = i + 1  # 1-based for Sheets API
                break
        if summary_start_row is None:
            # Not found, so place after last row + 2
            summary_start_row = len(sheet_data) + 2
        # Write header
        sheet.values().update(
            spreadsheetId=SHEET_ID,
            range=f"'{week_title}'!A{summary_start_row}",
            valueInputOption="RAW",
            body={"values": [summary_header]}
        ).execute()
        # Format header row: bold, background color
        header_format_request = {
            "repeatCell": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": summary_start_row-1,
                    "endRowIndex": summary_start_row,
                    "startColumnIndex": 0,
                    "endColumnIndex": 2
                },
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": {"red": 0.8, "green": 0.9, "blue": 1.0},
                        "textFormat": {"bold": True}
                    }
                },
                "fields": "userEnteredFormat(backgroundColor,textFormat)"
            }
        }
        build("sheets", "v4", credentials=creds).spreadsheets().batchUpdate(
            spreadsheetId=SHEET_ID,
            body={"requests": [header_format_request]}
        ).execute()
        # Write/update summary table rows
        # Only format and write rows for valid players (non-empty name, not header)
        valid_summary_rows = []
        for idx, player_name in enumerate(player_names):
            if not player_name or player_name.strip().lower() in ['date', 'away', 'home', 'line', 'time', 'result', 'spread', 'covered']:
                continue
            valid_summary_rows.append((idx, player_name))
        for row_idx, player_name in valid_summary_rows:
            total_formula_parts = []
            for section_cells in section_subtotals:
                if row_idx < len(section_cells):
                    cell_ref = section_cells[row_idx]
                    total_formula_parts.append(f"{cell_ref}")
            if total_formula_parts:
                total_formula = f"=SUM({','.join(total_formula_parts)})"
            else:
                total_formula = ''
            row = [player_name, total_formula]
            sheet.values().update(
                spreadsheetId=SHEET_ID,
                range=f"'{week_title}'!A{summary_start_row+row_idx+1}",
                valueInputOption="USER_ENTERED",
                body={"values": [row]}
            ).execute()
            # Format player row: alternate background color for readability
            player_format_request = {
                "repeatCell": {
                    "range": {
                        "sheetId": sheet_id,
                        "startRowIndex": summary_start_row+row_idx,
                        "endRowIndex": summary_start_row+row_idx+1,
                        "startColumnIndex": 0,
                        "endColumnIndex": 2
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": {"red": 1.0, "green": 1.0, "blue": 0.95} if row_idx%2==0 else {"red": 0.97, "green": 0.97, "blue": 0.9}
                        }
                    },
                    "fields": "userEnteredFormat.backgroundColor"
                }
            }
            build("sheets", "v4", credentials=creds).spreadsheets().batchUpdate(
                spreadsheetId=SHEET_ID,
                body={"requests": [player_format_request]}
            ).execute()

    except HttpError as err:
        print(f"An error occurred: {err}")

if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    import argparse
    parser = argparse.ArgumentParser(description="Update CFB game results in Google Sheet.")
    parser.add_argument('--week', type=int, default=1, help='Week number')
    parser.add_argument('--year', type=int, default=None, help='year year')
    args = parser.parse_args()
    config = load_config()
    SHEET_ID = config.get("sheet_id", "")
    update_results_in_sheet(args.week, args.year)
