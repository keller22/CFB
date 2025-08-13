import os
import requests
import json
from datetime import datetime
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# CONFIGURATION
SHEET_ID = ''  # Replace with your Google Sheet ID
WEEK = 1  # Set the week number you want to fetch
MAX_PEOPLE = 15
MAX_GAMES = 32


# Google Sheets API setup
SCOPES = [
    'https://www.googleapis.com/auth/spreadsheets'
]
CREDENTIALS_FILE = 'credentials.json'  # Place your credentials.json in the project root

def get_cfb_games(week, season=None, classification="fbs"):
    if os.getenv("USE_TEST_DATA") == "1":
        with open("games_test.json") as f:
            games = json.load(f)
        with open("lines_test.json") as f:
            lines_data = json.load(f)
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
        # Fetch games
        resp = requests.get(url, headers=headers)
        resp.raise_for_status()
        games = resp.json()
        # Save games to file for testing
        with open("games_test.json", "w") as f:
            json.dump(games, f, indent=2)

        # Fetch lines with same params
        lines_url = (
            f'https://api.collegefootballdata.com/lines'
            f'?year={season or datetime.now().year}'
            f'&week={week}'
            f'&seasonType=regular'
            f'&classification={classification}'
        )
        lines_resp = requests.get(lines_url, headers=headers)
        lines_resp.raise_for_status()
        lines_data = lines_resp.json()
        # Save lines to file for testing
        with open("lines_test.json", "w") as f:
            json.dump(lines_data, f, indent=2)

    # Map gameId to formattedSpread (print debug info for providers and spreads)
    gameid_to_spread = {}
    for line in lines_data:
        game_id = line.get('id')
        formatted_spread = None
        if line.get('lines'):
            # print(f"GameId: {game_id} has {len(line['lines'])} line(s):")
            # for l in line['lines']:
                # print(f"  Provider: {l.get('provider')}, Spread: {l.get('spread')}, FormattedSpread: {l.get('formattedSpread')}")
            # Try to find consensus (debug: print all providers)
            # consensus = next((l for l in line['lines'] if l.get('provider') == 'consensus'), None)
            # if consensus and consensus.get('formattedSpread') is not None:
            #     formatted_spread = consensus['formattedSpread']
            # else:
            # Fallback to first available with formattedSpread
            for l in line['lines']:
                if l.get('formattedSpread') is not None:
                    formatted_spread = l['formattedSpread']
                    break
        if formatted_spread is not None:
            gameid_to_spread[game_id] = formatted_spread

    # Helper to check if a team is SEC
    def is_sec_team(team_name):
        sec_teams = {
            'Alabama', 'Arkansas', 'Auburn', 'Florida', 'Georgia', 'Kentucky', 'LSU', 'Mississippi State',
            'Missouri', 'Ole Miss', 'South Carolina', 'Tennessee', 'Texas A&M', 'Vanderbilt', 'Oklahoma', 'Texas'
        }
        return team_name in sec_teams

    # Separate SEC vs SEC games
    sec_games = []
    non_sec_games = []
    for g in games:
        home = g.get('homeTeam', '')
        away = g.get('awayTeam', '')
        if is_sec_team(home) and is_sec_team(away):
            sec_games.append(g)
        else:
            non_sec_games.append(g)

    # Sort non-SEC games by ELO equation
    def elo_sort_key(g):
        h_ELO = g.get('homePregameElo') or 0
        a_ELO = g.get('awayPregameElo') or 0
        alpha = 1.2
        beta = 0.8
        home_adv = 55
        Emin = 1200
        Emax = 2000
        avg_elo = (h_ELO + a_ELO) / 2
        norm_elo = max(min((avg_elo - Emin) / (Emax - Emin), 1), 0)
        norm_elo = norm_elo ** alpha
        win_prob = 1 / (1 + 10 ** (-((h_ELO + home_adv) - a_ELO) / 400))
        balance = (1 - 2 * abs(win_prob - 0.5)) ** beta
        return norm_elo * balance * 100

    non_sec_games = sorted(
        non_sec_games,
        key=elo_sort_key,
        reverse=True
    )

    # Always include all SEC vs SEC games, then fill with top non-SEC games
    selected_games = sec_games + non_sec_games
    selected_games = selected_games[:MAX_GAMES]
    # Sort final selection by start time (chronologically)
    selected_games = sorted(
        selected_games,
        key=lambda g: g.get('startDate') or ''
    )

    # Attach spread to each game
    for g in selected_games:
        g['spread'] = gameid_to_spread.get(g.get('id'))

    return selected_games

def format_game_row(game):
    home = game.get('homeTeam', '')
    away = game.get('awayTeam', '')
    time = game.get('startDate', '')
    # network is not present in this endpoint
    network = ''
    spread = game.get('spread', '')
    return [f"{away} at {home}", time, network, spread]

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

def main():
    creds = get_credentials()
    try:
        service = build("sheets", "v4", credentials=creds)
        sheet = service.spreadsheets()

        # Fetch games
        games = get_cfb_games(WEEK)
        if not games:
            print("No games found for the given week.")
            return

        # Only use up to MAX_GAMES games
        games = games[:MAX_GAMES]
        columns = []
        date_weekdays = []  # Store weekday index for each game column
        import pytz
        central = pytz.timezone('US/Central')
        for game in games:
            info = format_game_row(game)
            dt = info[1]
            try:
                dt_obj = datetime.fromisoformat(dt.replace('Z', '+00:00')) if dt else None
                if dt_obj and dt_obj.tzinfo is None:
                    dt_obj = dt_obj.replace(tzinfo=pytz.UTC)
                if dt_obj:
                    dt_central = dt_obj.astimezone(central)
                else:
                    dt_central = None
            except Exception:
                dt_central = None
            date_str = dt_central.strftime('%m/%d') if dt_central else ''
            time_str = dt_central.strftime('%I:%M %p').lstrip('0') if dt_central else ''
            away = info[0].split(' at ')[0] if ' at ' in info[0] else ''
            home = info[0].split(' at ')[1] if ' at ' in info[0] else ''
            line = info[3]  # This is the formatted spread from the API
            # Print debug info for lines
            print(f"Game: {away} at {home}, Line: {line}")
            col = [date_str, away, home, line, time_str]
            col.extend([''] * MAX_PEOPLE)
            columns.append(col)
            # Store weekday index (0=Monday, 6=Sunday)
            if dt_central:
                date_weekdays.append(dt_central.weekday())
            else:
                date_weekdays.append(None)

        # Split columns into two halves (top and bottom)
        half = (len(columns) + 1) // 2
        columns_top = columns[:half]
        columns_bottom = columns[half:]

        # Labels and player names
        player_names = [
            "Alice", "Bob", "Charlie", "Dana", "Eli", "Fay", "Gus", "Hana", "Ivan", "Jill",
            "Kurt", "Lila", "Mona", "Nate", "Omar"
        ]
        labels = ["Date", "Away", "Home", "Line", "Time"] + player_names[:MAX_PEOPLE]

        # Transpose for top and bottom
        transposed_top = list(map(list, zip(*columns_top))) if columns_top else []
        transposed_bottom = list(map(list, zip(*columns_bottom))) if columns_bottom else []

        # Insert labels as the first column for both
        for i, label in enumerate(labels):
            if transposed_top:
                transposed_top[i].insert(0, label)
            if transposed_bottom:
                transposed_bottom[i].insert(0, label)

        # Combine: top, then a blank row, then bottom (if any)
        sheet_data = []
        if transposed_top:
            sheet_data.extend(transposed_top)
        if transposed_bottom:
            # Add a blank row for spacing
            sheet_data.append([''] * len(transposed_top[0]))
            sheet_data.extend(transposed_bottom)

        sheet.values().update(
            spreadsheetId=SHEET_ID,
            range="A1",
            valueInputOption="RAW",
            body={"values": sheet_data}
        ).execute()

        # Add borders and formatting
        num_rows = len(sheet_data)
        num_cols = len(sheet_data[0]) if sheet_data else 0
        requests = []
        # Add outer border to the whole range
        requests.append({
            "updateBorders": {
                "range": {
                    "sheetId": 0,
                    "startRowIndex": 0,
                    "endRowIndex": num_rows,
                    "startColumnIndex": 0,
                    "endColumnIndex": num_cols
                },
                "top":    {"style": "SOLID_THICK", "color": {"red": 0, "green": 0, "blue": 0}},
                "bottom": {"style": "SOLID_THICK", "color": {"red": 0, "green": 0, "blue": 0}},
                "left":   {"style": "SOLID_THICK", "color": {"red": 0, "green": 0, "blue": 0}},
                "right":  {"style": "SOLID_THICK", "color": {"red": 0, "green": 0, "blue": 0}},
                "innerHorizontal": {"style": "SOLID", "color": {"red": 0.7, "green": 0.7, "blue": 0.7}},
                "innerVertical":   {"style": "SOLID", "color": {"red": 0.7, "green": 0.7, "blue": 0.7}}
            }
        })
        # Add a thick border under the 'Time' row (row index 4) for the first section
        requests.append({
            "updateBorders": {
                "range": {
                    "sheetId": 0,
                    "startRowIndex": 4,
                    "endRowIndex": 5,
                    "startColumnIndex": 0,
                    "endColumnIndex": num_cols
                },
                "bottom": {"style": "SOLID_MEDIUM", "color": {"red": 0.2, "green": 0.2, "blue": 0.2}}
            }
        })
        # Add a thick border above and below the 'Time' row for the second section (if present)
        if transposed_bottom:
            # The second section starts after a blank row, so offset is len(transposed_top) + 1
            second_section_offset = len(transposed_top) + 1
            second_time_row = second_section_offset + 4  # 4 for labels
            # Border above the second section (above 'Date' row)
            requests.append({
                "updateBorders": {
                    "range": {
                        "sheetId": 0,
                        "startRowIndex": second_section_offset,
                        "endRowIndex": second_section_offset + 1,
                        "startColumnIndex": 0,
                        "endColumnIndex": num_cols
                    },
                    "top": {"style": "SOLID_MEDIUM", "color": {"red": 0.2, "green": 0.2, "blue": 0.2}}
                }
            })
            # Border under the 'Time' row in the second section
            requests.append({
                "updateBorders": {
                    "range": {
                        "sheetId": 0,
                        "startRowIndex": second_time_row,
                        "endRowIndex": second_time_row + 1,
                        "startColumnIndex": 0,
                        "endColumnIndex": num_cols
                    },
                    "bottom": {"style": "SOLID_MEDIUM", "color": {"red": 0.2, "green": 0.2, "blue": 0.2}}
                }
            })
            # Apply header column formatting to second section
            requests.append({
                "repeatCell": {
                    "range": {
                        "sheetId": 0,
                        "startRowIndex": second_section_offset,
                        "endRowIndex": second_section_offset + len(transposed_bottom),
                        "startColumnIndex": 0,
                        "endColumnIndex": 1
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": {"red": 0.9, "green": 0.9, "blue": 0.95},
                            "textFormat": {"bold": True}
                        }
                    },
                    "fields": "userEnteredFormat(backgroundColor,textFormat)"
                }
            })
            # Apply top row (game labels) formatting to second section
            requests.append({
                "repeatCell": {
                    "range": {
                        "sheetId": 0,
                        "startRowIndex": second_section_offset,
                        "endRowIndex": second_section_offset + 1,
                        "startColumnIndex": 1,
                        "endColumnIndex": num_cols
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": {"red": 0.85, "green": 0.93, "blue": 0.98},
                            "textFormat": {"bold": True}
                        }
                    },
                    "fields": "userEnteredFormat(backgroundColor,textFormat)"
                }
            })
        # Bold and background for header column (first col)
        requests.append({
            "repeatCell": {
                "range": {
                    "sheetId": 0,
                    "startRowIndex": 0,
                    "endRowIndex": num_rows,
                    "startColumnIndex": 0,
                    "endColumnIndex": 1
                },
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": {"red": 0.9, "green": 0.9, "blue": 0.95},
                        "textFormat": {"bold": True}
                    }
                },
                "fields": "userEnteredFormat(backgroundColor,textFormat)"
            }
        })


        # Define 7 readable background colors for days of the week (0=Monday, 6=Sunday)
        weekday_colors = [
            {"red": 0.90, "green": 0.98, "blue": 0.90},  # Monday (light green)
            {"red": 0.90, "green": 0.95, "blue": 0.98},  # Tuesday (light blue)
            {"red": 0.98, "green": 0.90, "blue": 0.95},  # Wednesday (light pink)
            {"red": 0.98, "green": 0.98, "blue": 0.90},  # Thursday (light yellow)
            {"red": 0.95, "green": 0.90, "blue": 0.98},  # Friday (lavender)
            {"red": 0.90, "green": 0.98, "blue": 0.98},  # Saturday (aqua)
            {"red": 0.98, "green": 0.95, "blue": 0.90},  # Sunday (tan)
        ]

        # Color all cells in the date row (row index 0 in each section) using meta weekday info
        def color_date_row_by_weekday(row_offset, transposed_section, num_game_cols, weekday_list):
            for col in range(1, num_game_cols + 1):
                color = weekday_colors[weekday_list[col-1]] if col-1 < len(weekday_list) and weekday_list[col-1] is not None else weekday_colors[0]
                requests.append({
                    "repeatCell": {
                        "range": {
                            "sheetId": 0,
                            "startRowIndex": row_offset,
                            "endRowIndex": row_offset + 1,
                            "startColumnIndex": col,
                            "endColumnIndex": col + 1
                        },
                        "cell": {
                            "userEnteredFormat": {
                                "backgroundColor": color,
                                "textFormat": {"bold": True}
                            }
                        },
                        "fields": "userEnteredFormat(backgroundColor,textFormat)"
                    }
                })

        # Top section date row
        color_date_row_by_weekday(0, transposed_top, len(columns_top), date_weekdays[:len(columns_top)])
        # Bottom section date row
        if transposed_bottom:
            offset = len(transposed_top) + 1
            color_date_row_by_weekday(offset, transposed_bottom, len(columns_bottom), date_weekdays[len(columns_top):len(columns_top)+len(columns_bottom)])
        # Center align all cells
        requests.append({
            "repeatCell": {
                "range": {
                    "sheetId": 0,
                    "startRowIndex": 0,
                    "endRowIndex": num_rows,
                    "startColumnIndex": 0,
                    "endColumnIndex": num_cols
                },
                "cell": {
                    "userEnteredFormat": {
                        "horizontalAlignment": "CENTER",
                        "verticalAlignment": "MIDDLE"
                    }
                },
                "fields": "userEnteredFormat(horizontalAlignment,verticalAlignment)"
            }
        })
        # Auto resize columns
        requests.append({
            "autoResizeDimensions": {
                "dimensions": {
                    "sheetId": 0,
                    "dimension": "COLUMNS",
                    "startIndex": 0,
                    "endIndex": num_cols
                }
            }
        })
        # Send batchUpdate
        service.spreadsheets().batchUpdate(
            spreadsheetId=SHEET_ID,
            body={"requests": requests}
        ).execute()
    except HttpError as err:
        print(f"An error occurred: {err}")

if __name__ == "__main__":
    # Load .env if present
    from dotenv import load_dotenv
    load_dotenv()
    try:
        import pytz
    except ImportError:
        import sys
        import subprocess
        subprocess.check_call([sys.executable, '-m', 'pip', 'install', 'pytz'])
    main()
