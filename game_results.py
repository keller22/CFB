import os
import json
from datetime import datetime
import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# CONFIGURATION
SHEET_ID = ''  # Replace with your Google Sheet ID
SCOPES = [
    'https://www.googleapis.com/auth/spreadsheets'
]
CREDENTIALS_FILE = 'credentials.json'  # Place your credentials.json in the project root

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
        sheet_id = None
        for s in spreadsheet.get('sheets', []):
            if s.get('properties', {}).get('title') == week_title:
                sheet_id = s['properties']['sheetId']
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
        for result_row_idx in result_row_idxs:
            # ...existing code...
            label_row = sheet_data[result_row_idx-6] if result_row_idx >= 6 else sheet_data[0]
            num_games = len(label_row) - 1
            away_row = sheet_data[result_row_idx-5] if result_row_idx >= 5 else ['']
            home_row = sheet_data[result_row_idx-4] if result_row_idx >= 4 else ['']
            results_row = []
            covered_row = []
            # Track which columns have results
            columns_with_results = []
            for col in range(1, num_games+1):
                away = away_row[col] if col < len(away_row) else ''
                home = home_row[col] if col < len(home_row) else ''
                match = None
                for g in games:
                    if g.get('homeTeam') == home and g.get('awayTeam') == away:
                        match = g
                        break
                if match and match.get('id') in results:
                    columns_with_results.append(col)
                    res = results[match.get('id')]
                    nbsp = '\u00A0'
                    result_str = f"{res['homeTeam']}{nbsp}{res['homePoints']}\n{res['awayTeam']}{nbsp}{res['awayPoints']}"
                    # Find the spread row for this section only
                    # The spread row is always directly above the results row for the section
                    spread_row_idx = result_row_idx - 1
                    spread_val = None
                    spread_cell = None
                    if 0 <= spread_row_idx < len(sheet_data):
                        spread_row = sheet_data[spread_row_idx]
                        if col < len(spread_row):
                            spread_cell = spread_row[col]
                            try:
                                spread_val = float(spread_cell)
                            except Exception:
                                print(f"Warning: Could not parse spread value '{spread_cell}' for col {col} (game {home} vs {away})")
                                spread_val = None
                        else:
                            print(f"Warning: Spread row too short for col {col} (game {home} vs {away})")
                    else:
                        print(f"Warning: Could not find Spread row for col {col} (game {home} vs {away})")
                    home_points = res['homePoints']
                    away_points = res['awayPoints']
                    home_team = res['homeTeam']
                    away_team = res['awayTeam']
                    if spread_val is not None and home_points != '' and away_points != '':
                        try:
                            home_points_val = float(home_points)
                            away_points_val = float(away_points)
                            margin = home_points_val - away_points_val
                            # print(f"Calculating coverage for {home_team} vs {away_team}: home {home_points_val}, away {away_points_val}, spread {spread_val}")
                            if spread_val < 0:
                                covered = home_team if margin > abs(spread_val) else away_team
                            elif spread_val > 0:
                                covered = away_team if (away_points_val - home_points_val) > spread_val else home_team
                            else:
                                covered = home_team if margin > 0 else away_team if margin < 0 else ''
                        except Exception:
                            print(f"Warning: Could not compute coverage for {home_team} vs {away_team}")
                            covered = ''
                    else:
                        covered = ''
                else:
                    result_str = ''
                    covered = ''
                results_row.append(result_str)
                covered_row.append(covered)
            # Update the results row (columns 2 onward)
            start_col = 2
            end_col = start_col + num_games - 1
            def col_letter(n):
                result = ''
                while n > 0:
                    n, rem = divmod(n-1, 26)
                    result = chr(65 + rem) + result
                return result
            start_letter = col_letter(start_col)
            end_letter = col_letter(end_col)
            range_str = f"'{week_title}'!{start_letter}{result_row_idx+1}:{end_letter}{result_row_idx+1}"
            sheet.values().update(
                spreadsheetId=SHEET_ID,
                range=range_str,
                valueInputOption="RAW",
                body={"values": [results_row]}
            ).execute()
            covered_range_str = f"'{week_title}'!{start_letter}{result_row_idx+2}:{end_letter}{result_row_idx+2}"
            sheet.values().update(
                spreadsheetId=SHEET_ID,
                range=covered_range_str,
                valueInputOption="RAW",
                body={"values": [covered_row]}
            ).execute()
            # Set wrap strategy for results cells and auto-resize columns
            start_idx = start_col - 1
            end_idx = start_idx + num_games
            batch_requests = [
                {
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
                },
                {
                    "autoResizeDimensions": {
                        "dimensions": {
                            "sheetId": sheet_id,
                            "dimension": "COLUMNS",
                            "startIndex": start_idx,
                            "endIndex": end_idx
                        }
                    }
                },
                {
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
                }
            ]
            # Color player picks: all rows after the covered row up to the next header or blank row
            max_player_rows = 15
            covered_row_idx = result_row_idx + 1
            first_player_row = covered_row_idx + 1
            # Color player picks: all rows after the covered row up to max_player_rows
            for player_row_idx in range(first_player_row, first_player_row + max_player_rows):
                if player_row_idx >= len(sheet_data):
                    break
                player_row = sheet_data[player_row_idx]
                # Only skip if header row, do not break
                if not player_row or player_row[0].strip().lower() in ['date', 'away', 'home', 'line', 'time', 'result', 'spread', 'covered']:
                    continue
                pick_formats = []
                for col in range(start_idx, end_idx):
                    # Only color if this column has results
                    sheet_col_index = col - start_idx + 1  # columns_with_results uses 1-based index
                    if sheet_col_index not in columns_with_results:
                        continue
                    pick = player_row[col] if col < len(player_row) else ''
                    covered = covered_row[col - start_idx] if (col - start_idx) < len(covered_row) else ''
                    # Always color the cell: red if empty, green if correct, red if incorrect
                    if pick.strip() == '':
                        color = {"red": 1, "green": 0.5, "blue": 0.5}  # light red for empty
                    elif pick.strip().lower() == covered.strip().lower():
                        color = {"red": 0.7, "green": 1, "blue": 0.7}  # green for correct
                    else:
                        color = {"red": 1, "green": 0.7, "blue": 0.7}  # red for incorrect
                    pick_formats.append({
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
                if pick_formats:
                    batch_requests.extend(pick_formats)
            build("sheets", "v4", credentials=creds).spreadsheets().batchUpdate(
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
        print(f"Updated results for week {week} in spreadsheet.")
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
    update_results_in_sheet(args.week, args.year)
