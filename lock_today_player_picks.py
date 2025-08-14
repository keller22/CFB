import os
import json
from datetime import datetime
import pytz
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
import yaml

def unlock_player_picks(date_arg):
    creds = get_credentials()
    try:
        service = build("sheets", "v4", credentials=creds)
        # Format date argument as MM/DD
        if len(date_arg) == 4:
            month = date_arg[:2]
            day = date_arg[2:]
            date_str = f"{month}/{day}"
        else:
            print("--date argument must be in MMDD format, e.g. 0831")
            return
        # Fetch all protected ranges
        protections = service.spreadsheets().get(
            spreadsheetId=SHEET_ID,
            fields="sheets(protectedRanges)"
        ).execute().get("sheets", [])
        unlock_requests = []
        for sheet_info in protections:
            for pr in sheet_info.get("protectedRanges", []):
                desc = pr.get("description", "")
                if f"Lock player pick for date {date_str}" in desc:
                    unlock_requests.append({
                        "deleteProtectedRange": {
                            "protectedRangeId": pr["protectedRangeId"]
                        }
                    })
        if unlock_requests:
            service.spreadsheets().batchUpdate(
                spreadsheetId=SHEET_ID,
                body={"requests": unlock_requests}
            ).execute()
            print(f"Unlocked player pick cells for games on {date_str}!")
        else:
            print(f"No protected ranges found for date {date_str}.")
    except HttpError as err:
        print(f"An error occurred: {err}")


# CONFIGURATION
SHEET_ID = ''  # Replace with your Google Sheet ID
OWNER_EMAIL = ''  # Replace with the email of the owner who can edit protected ranges
MAX_PEOPLE = 10  # Maximum number of people allowed to make picks
SCOPES = [
    'https://www.googleapis.com/auth/spreadsheets'
]
CREDENTIALS_FILE = 'credentials.json'  # Place your credentials.json in the project root

# Function to load config values from config/config.yml
def load_config():
    config_path = os.path.join(os.path.dirname(__file__), "config", "config.yml")
    with open(config_path, "r") as f:
        return yaml.safe_load(f)

# Helper to get credentials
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

def lock_today_player_picks(date_arg, week):
    creds = get_credentials()
    try:
        service = build("sheets", "v4", credentials=creds)
        sheet = service.spreadsheets()
        # Determine sheet name and sheetId
        week_title = f"Week {week}"
        spreadsheet = sheet.get(spreadsheetId=SHEET_ID).execute()
        sheet_id = None
        for s in spreadsheet.get('sheets', []):
            if s.get('properties', {}).get('title') == week_title:
                sheet_id = s['properties']['sheetId']
                break
        if sheet_id is None:
            print(f"Sheet for {week_title} does not exist. Please create it first.")
            return
        range_str = f"'{week_title}'!A1:Z100"
        # Fetch sheet data
        sheet_data = sheet.values().get(
            spreadsheetId=SHEET_ID,
            range=range_str
        ).execute().get('values', [])
        # Format date argument as MM/DD
        if len(date_arg) == 4:
            month = date_arg[:2]
            day = date_arg[2:]
            date_str = f"{month}/{day}"
        else:
            print("--date argument must be in MMDD format, e.g. 0831")
            return
        # Find all 'Date' rows (top of each section)
        date_row_idxs = []
        for i, row in enumerate(sheet_data):
            if row and row[0].strip().lower() == 'date':
                date_row_idxs.append(i)
        if not date_row_idxs:
            print("No 'Date' row found in sheet.")
            return
        batch_requests = []
        for section_idx, date_row_idx in enumerate(date_row_idxs):
            # Find columns where date matches argument
            date_row = sheet_data[date_row_idx]
            num_games = len(date_row) - 1
            target_cols = []
            for col in range(1, num_games+1):
                cell_date = date_row[col].strip() if col < len(date_row) else ''
                if cell_date == date_str:
                    target_cols.append(col)
            if not target_cols:
                continue
            # Player pick rows start at row index date_row_idx + 8, for MAX_PEOPLE rows
            for person_idx in range(MAX_PEOPLE):
                row_idx = date_row_idx + 8 + person_idx
                for col in target_cols:
                    batch_requests.append({
                        "addProtectedRange": {
                            "protectedRange": {
                                "range": {
                                    "sheetId": sheet_id,
                                    "startRowIndex": row_idx,
                                    "endRowIndex": row_idx+1,
                                    "startColumnIndex": col,
                                    "endColumnIndex": col+1
                                },
                                "description": f"Lock player pick for date {date_str} (row {row_idx+1}, col {col+1})",
                                "editors": {
                                    "users": [OWNER_EMAIL]
                                },
                                "warningOnly": False
                            }
                        }
                    })
        if batch_requests:
            service.spreadsheets().batchUpdate(
                spreadsheetId=SHEET_ID,
                body={"requests": batch_requests}
            ).execute()
            print(f"Locked player pick cells for games on {date_str}!")
        else:
            print(f"No player pick cells to lock for date {date_str}.")
    except HttpError as err:
        print(f"An error occurred: {err}")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Lock or unlock player pick cells for a given date in MMDD format.")
    parser.add_argument('--date', type=str, required=True, help='Date in MMDD format (e.g. 0831)')
    parser.add_argument('--week', type=int, required=True, help='Week number (e.g. 1)')
    parser.add_argument('--unlock', action='store_true', help='Unlock player pick cells for the given date')
    args = parser.parse_args()
    config = load_config()
    SHEET_ID = config.get("sheet_id", "")
    OWNER_EMAIL = config.get("owner_email", "")
    player_names = config.get("player_names", [])
    MAX_PEOPLE = len(player_names)
    if args.unlock:
        unlock_player_picks(args.date)
    else:
        lock_today_player_picks(args.date, week=args.week)
