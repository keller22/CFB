import os
import json
import requests
from datetime import datetime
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
import os
import requests
from datetime import datetime

def get_game_results(week, season=None, classification="fbs"):
    """
    Query the games API for the given week and return a dict mapping gameId to
    {homeTeam, homePoints, awayTeam, awayPoints} for games with final scores.
    """
    if os.getenv("USE_TEST_DATA") == "1":
        with open("games_test.json") as f:
            games = json.load(f)
    else:
        api_key = os.getenv('CFB_API_KEY')
        url = (
            f'https://api.collegefootballdata.com/games'
            f'?year={season or datetime.now().year}'
            f'&week={week}'
            f'&seasonType=regular'
            f'&classification={classification}'
        )
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        resp = requests.get(url, headers=headers)
        resp.raise_for_status()
        games = resp.json()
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
def update_results_in_sheet(week, season=None, classification="fbs"):
    creds = get_credentials()
    try:
        service = build("sheets", "v4", credentials=creds)
        sheet = service.spreadsheets()
        results = get_game_results(week, season, classification)

        # Fetch games to get order and mapping
        if os.getenv("USE_TEST_DATA") == "1":
            with open("games_test.json") as f:
                games = json.load(f)
        else:
            print("calling CFB API...")
            api_key = os.getenv('CFB_API_KEY')
            url = (
                f'https://api.collegefootballdata.com/games'
                f'?year={season or datetime.now().year}'
                f'&week={week}'
                f'&seasonType=regular'
                f'&classification={classification}'
            )
            headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
            resp = requests.get(url, headers=headers)
            resp.raise_for_status()
            games = resp.json()

        # Get sheet data and find all 'Result' rows (for each section)
        sheet_data = sheet.values().get(
            spreadsheetId=SHEET_ID,
            range="A1:Z100"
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
            # Find the number of columns in this section (skip blank rows)
            label_row = sheet_data[result_row_idx-6] if result_row_idx >= 6 else sheet_data[0]
            num_games = len(label_row) - 1  # exclude label column
            # Find the game names in this section (from Home/Away rows)
            away_row = sheet_data[result_row_idx-5] if result_row_idx >= 5 else ['']
            home_row = sheet_data[result_row_idx-4] if result_row_idx >= 4 else ['']
            # Build results and covered for each column
            results_row = []
            covered_row = []
            for col in range(1, num_games+1):
                away = away_row[col] if col < len(away_row) else ''
                home = home_row[col] if col < len(home_row) else ''
                # Find matching game in API response
                match = None
                for g in games:
                    if g.get('homeTeam') == home and g.get('awayTeam') == away:
                        match = g
                        break
                if match and match.get('id') in results:
                    res = results[match.get('id')]
                    nbsp = '\u00A0'
                    result_str = f"{res['homeTeam']}{nbsp}{res['homePoints']}\n{res['awayTeam']}{nbsp}{res['awayPoints']}"
                    # Find the spread row by label
                    spread_row_idx = None
                    for idx, row in enumerate(sheet_data):
                        if row and row[0].strip().lower() == 'spread':
                            spread_row_idx = idx
                            break
                    spread_val = None
                    spread_cell = None
                    if spread_row_idx is not None:
                        spread_row = sheet_data[spread_row_idx] if spread_row_idx < len(sheet_data) else []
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
                    # Only compute if spread and scores are present
                    if spread_val is not None and home_points != '' and away_points != '':
                        try:
                            home_points_val = float(home_points)
                            away_points_val = float(away_points)
                            margin = home_points_val - away_points_val
                            if spread_val < 0:
                                # Home favored
                                covered = home_team if margin > abs(spread_val) else away_team
                            elif spread_val > 0:
                                # Away favored
                                covered = away_team if (away_points_val - home_points_val) > spread_val else home_team
                            else:
                                # Pick'em, use winner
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
            start_col = 2  # B
            end_col = start_col + num_games - 1
            def col_letter(n):
                result = ''
                while n > 0:
                    n, rem = divmod(n-1, 26)
                    result = chr(65 + rem) + result
                return result
            start_letter = col_letter(start_col)
            end_letter = col_letter(end_col)
            range_str = f"{start_letter}{result_row_idx+1}:{end_letter}{result_row_idx+1}"
            sheet.values().update(
                spreadsheetId=SHEET_ID,
                range=range_str,
                valueInputOption="RAW",
                body={"values": [results_row]}
            ).execute()
            # Update the covered row (one row below results)
            covered_range_str = f"{start_letter}{result_row_idx+2}:{end_letter}{result_row_idx+2}"
            sheet.values().update(
                spreadsheetId=SHEET_ID,
                range=covered_range_str,
                valueInputOption="RAW",
                body={"values": [covered_row]}
            ).execute()
            # Set wrap strategy for results cells and auto-resize columns
            sheet_id = 0  # Default to first sheet; change if needed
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
                }
            ]
            build("sheets", "v4", credentials=creds).spreadsheets().batchUpdate(
                spreadsheetId=SHEET_ID,
                body={"requests": batch_requests}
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
    parser.add_argument('--season', type=int, default=None, help='Season year')
    args = parser.parse_args()
    update_results_in_sheet(args.week, args.season)
