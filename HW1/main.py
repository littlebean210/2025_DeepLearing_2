"""
Google Calendar Todo Sync
마크다운 투두리스트를 구글 캘린더와 동기화하는 프로그램
"""

import os
import json
import re
import time
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Any, Optional

# 외부 라이브러리
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
import markdown
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# GUI 라이브러리
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox, filedialog

# 설정 파일 경로
CONFIG_FILE = "config.json"

# 기본 설정
DEFAULT_CONFIG = {
    "watch_folder_path": r"C:\Users\YourName\Documents\Todo",
    "calendar_id": "primary",
    "credentials_file": "credentials.json"
}

# Google Calendar API 스코프
SCOPES = ['https://www.googleapis.com/auth/calendar']

def load_config():
    """설정 파일을 로드하는 함수"""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                config = json.load(f)
                # 기본값과 병합
                for key, value in DEFAULT_CONFIG.items():
                    if key not in config:
                        config[key] = value
                return config
        except Exception as e:
            print(f"설정 파일 로드 중 오류: {e}")
    
    # 설정 파일이 없으면 기본값으로 생성
    save_config(DEFAULT_CONFIG)
    return DEFAULT_CONFIG.copy()

def save_config(config):
    """설정 파일을 저장하는 함수"""
    try:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        print(f"설정 파일 저장 중 오류: {e}")
        return False

# 설정 로드
config = load_config()
WATCH_FOLDER_PATH = config["watch_folder_path"]
CALENDAR_ID = config["calendar_id"]
CREDENTIALS_FILE = config["credentials_file"]

def authenticate_google_calendar():
    """
    구글 캘린더 API 인증 함수
    
    Returns:
        googleapiclient.discovery.Resource: 구글 캘린더 서비스 객체
        None: 인증 실패 시
    """
    try:
        credentials = None
        token_file = 'token.json'
        
        # 기존 토큰 파일이 있는지 확인
        if os.path.exists(token_file):
            credentials = Credentials.from_authorized_user_file(token_file, SCOPES)
            print("기존 토큰 파일을 찾았습니다.")
        
        # 토큰이 없거나 유효하지 않은 경우
        if not credentials or not credentials.valid:
            if credentials and credentials.expired and credentials.refresh_token:
                print("토큰을 갱신하는 중...")
                credentials.refresh(Request())
                print("토큰 갱신 완료!")
            else:
                # credentials.json 파일 확인
                if not os.path.exists(CREDENTIALS_FILE):
                    print(f"오류: {CREDENTIALS_FILE} 파일을 찾을 수 없습니다.")
                    print("Google Cloud Console에서 OAuth 2.0 클라이언트 ID를 다운로드하여 credentials.json으로 저장하세요.")
                    print("다음 단계를 따라주세요:")
                    print("1. https://console.cloud.google.com/ 접속")
                    print("2. 프로젝트 생성 또는 선택")
                    print("3. 'API 및 서비스' > '사용자 인증 정보' 이동")
                    print("4. '사용자 인증 정보 만들기' > 'OAuth 2.0 클라이언트 ID' 선택")
                    print("5. 애플리케이션 유형: '데스크톱 애플리케이션' 선택")
                    print("6. JSON 파일 다운로드 후 credentials.json으로 저장")
                    return None
                
                print("OAuth 2.0 인증을 시작합니다...")
                print("웹 브라우저가 열리면 구글 계정으로 로그인하고 권한을 승인해주세요.")
                
                # OAuth 2.0 흐름 시작
                flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
                credentials = flow.run_local_server(port=0)
                print("인증이 완료되었습니다!")
            
            # 토큰을 파일에 저장
            with open(token_file, 'w') as token:
                token.write(credentials.to_json())
            print(f"토큰이 {token_file}에 저장되었습니다.")
        
        # 구글 캘린더 서비스 객체 생성
        service = build('calendar', 'v3', credentials=credentials)
        print("구글 캘린더 API 연결 성공!")
        return service
        
    except FileNotFoundError as e:
        print(f"파일을 찾을 수 없습니다: {e}")
        return None
    except Exception as e:
        print(f"구글 캘린더 API 인증 중 오류 발생: {e}")
        return None

def sync_to_google_calendar(file_path: str, service) -> Dict[str, Any]:
    """
    마크다운 투두리스트와 구글 캘린더를 동기화하는 함수
    
    Args:
        file_path (str): 마크다운 파일 경로
        service: 구글 캘린더 서비스 객체
        
    Returns:
        Dict[str, Any]: 동기화 결과 (성공 여부와 통계 포함)
    """
    if not service:
        print("구글 캘린더 서비스가 초기화되지 않았습니다.")
        return {'success': False, 'error': 'Service not initialized'}
    
    try:
        print(f"\n=== {os.path.basename(file_path)} 동기화 시작 ===")
        
        # 1. 마크다운에서 현재 투두리스트 데이터 가져오기
        current_todos = parse_markdown_todos(file_path)
        print(f"마크다운에서 {len(current_todos)}개의 투두 항목을 찾았습니다.")
        
        # 2. 구글 캘린더에서 기존 이벤트 가져오기
        existing_events = get_calendar_events(service, CALENDAR_ID)
        print(f"캘린더에서 {len(existing_events)}개의 기존 이벤트를 찾았습니다.")
        
        # 3. 동기화 로직 실행
        sync_result = perform_sync(service, current_todos, existing_events, file_path)
        
        print(f"=== 동기화 완료: {sync_result['added']}개 추가, {sync_result['updated']}개 수정, {sync_result['deleted']}개 삭제 ===")
        
        return {
            'success': True,
            'todos_found': len(current_todos),
            'events_found': len(existing_events),
            'added': sync_result['added'],
            'updated': sync_result['updated'],
            'deleted': sync_result['deleted']
        }
        
    except Exception as e:
        print(f"동기화 중 오류 발생: {e}")
        return {'success': False, 'error': str(e)}

def get_calendar_events(service, calendar_id: str) -> List[Dict[str, Any]]:
    """
    구글 캘린더에서 이벤트 목록을 가져오는 함수
    
    Args:
        service: 구글 캘린더 서비스 객체
        calendar_id (str): 캘린더 ID
        
    Returns:
        List[Dict[str, Any]]: 이벤트 목록
    """
    events = []
    
    try:
        # 캘린더 이벤트 목록 가져오기
        events_result = service.events().list(
            calendarId=calendar_id,
            timeMin=datetime.now().isoformat() + 'Z',
            maxResults=1000,
            singleEvents=True,
            orderBy='startTime'
        ).execute()
        
        items = events_result.get('items', [])
        
        for event in items:
            # 투두 관련 이벤트만 필터링 (📝 이모지가 있는 이벤트)
            summary = event.get('summary', '')
            if '📝' in summary:
                events.append({
                    'id': event['id'],
                    'summary': summary,
                    'description': event.get('description', ''),
                    'start': event.get('start', {}),
                    'end': event.get('end', {}),
                    'colorId': event.get('colorId'),
                    'file_path': extract_file_path_from_description(event.get('description', '')),
                    'original_title': summary.replace('📝 ', '') if summary.startswith('📝 ') else summary
                })
        
        print(f"투두 관련 이벤트 {len(events)}개를 찾았습니다.")
        
    except Exception as e:
        print(f"캘린더 이벤트 가져오기 중 오류: {e}")
    
    return events

def extract_file_path_from_description(description: str) -> str:
    """이벤트 설명에서 파일 경로를 추출하는 함수"""
    lines = description.split('\n')
    for line in lines:
        if line.startswith('파일: '):
            return line.replace('파일: ', '')
    return ''

def extract_date_from_event(event: Dict[str, Any]) -> Optional[str]:
    """이벤트에서 날짜 정보를 추출하는 함수"""
    try:
        start = event.get('start', {})
        if 'dateTime' in start:
            # 날짜시간 형식인 경우
            date_str = start['dateTime']
            if 'T' in date_str:
                date_str = date_str.split('T')[0]
            return date_str
        elif 'date' in start:
            # 날짜만 있는 경우
            return start['date']
    except Exception:
        pass
    return None

def remove_duplicate_events(events: List[Dict[str, Any]], service=None, calendar_id: str = None) -> List[Dict[str, Any]]:
    """중복 이벤트를 제거하는 함수 (같은 제목과 날짜를 가진 이벤트 중 가장 최근 것만 유지)"""
    seen = {}  # (title, date) -> event_id 매핑
    unique_events = []
    duplicates_removed = 0
    
    for event in events:
        title = event['original_title']
        date = extract_date_from_event(event)
        key = (title, date)
        
        if key in seen:
            # 중복 발견 - 기존 이벤트 삭제하고 새 이벤트 유지
            duplicate_id = seen[key]
            # 기존 이벤트를 unique_events에서 제거
            unique_events = [e for e in unique_events if e['id'] != duplicate_id]
            
            # 실제 캘린더에서 중복 이벤트 삭제
            if service and calendar_id:
                try:
                    service.events().delete(calendarId=calendar_id, eventId=duplicate_id).execute()
                    print(f"🗑️ 중복 이벤트 삭제: {title}" + (f" ({date})" if date else ""))
                except Exception as e:
                    print(f"❌ 중복 이벤트 삭제 실패: {e}")
            
            duplicates_removed += 1
        
        seen[key] = event['id']
        unique_events.append(event)
    
    if duplicates_removed > 0:
        print(f"✅ {duplicates_removed}개의 중복 이벤트가 제거되었습니다.")
    
    return unique_events

def perform_sync(service, current_todos: List[Dict[str, Any]], existing_events: List[Dict[str, Any]], file_path: str) -> Dict[str, int]:
    """
    실제 동기화 로직을 수행하는 함수
    
    Args:
        service: 구글 캘린더 서비스 객체
        current_todos: 현재 마크다운 투두리스트
        existing_events: 기존 캘린더 이벤트
        file_path: 마크다운 파일 경로
        
    Returns:
        Dict[str, int]: 동기화 결과 통계
    """
    result = {'added': 0, 'updated': 0, 'deleted': 0}
    
    # 현재 파일과 관련된 이벤트만 필터링
    file_events = [event for event in existing_events if event['file_path'] == file_path]
    
    # 중복 이벤트 제거 (같은 제목과 날짜를 가진 이벤트가 여러 개 있는 경우)
    file_events = remove_duplicate_events(file_events, service, CALENDAR_ID)
    
    # 1. 새 항목 추가
    for todo in current_todos:
        if todo['status'] == 'todo':  # 미완료 투두만 캘린더에 추가
            # 이미 존재하는 이벤트인지 확인 (제목과 날짜 모두 고려)
            existing_event = find_matching_event(file_events, todo)
            
            if not existing_event:
                # 새 이벤트 생성
                if create_calendar_event(service, todo, CALENDAR_ID):
                    result['added'] += 1
                    print(f"✅ 추가: {todo['title']}" + (f" ({todo['date']})" if todo['date'] else ""))
            else:
                # 기존 이벤트가 있으면 업데이트 확인
                if update_calendar_event(service, existing_event, todo):
                    result['updated'] += 1
                    print(f"🔄 수정: {todo['title']}" + (f" ({todo['date']})" if todo['date'] else ""))
    
    # 2. 삭제할 이벤트 찾기 (마크다운에는 없는데 캘린더에만 있는 것)
    for event in file_events:
        # 해당 이벤트가 현재 투두리스트에 있는지 확인 (제목과 날짜 모두 고려)
        matching_todo = find_matching_todo(current_todos, event)
        
        if not matching_todo or matching_todo['status'] == 'done':
            # 마크다운에 없거나 완료된 투두는 캘린더에서 삭제
            if delete_calendar_event(service, event['id'], CALENDAR_ID):
                result['deleted'] += 1
                event_date = extract_date_from_event(event)
                print(f"❌ 삭제: {event['original_title']}" + (f" ({event_date})" if event_date else ""))
    
    return result

def find_matching_event(events: List[Dict[str, Any]], todo: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """제목과 날짜로 매칭되는 이벤트를 찾는 함수"""
    for event in events:
        # 제목이 일치하는지 확인
        if event['original_title'] == todo['title']:
            # 날짜 정보가 있는 경우 날짜도 비교
            if todo['date']:
                event_date = extract_date_from_event(event)
                if event_date == todo['date']:
                    return event
            else:
                # 날짜가 없는 경우 제목만으로 매칭
                return event
    return None

def find_matching_todo(todos: List[Dict[str, Any]], event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """이벤트와 매칭되는 투두를 찾는 함수 (제목과 날짜 모두 고려)"""
    event_title = event['original_title']
    event_date = extract_date_from_event(event)
    
    for todo in todos:
        if todo['title'] == event_title:
            # 날짜 정보가 있는 경우 날짜도 비교
            if event_date and todo['date']:
                if event_date == todo['date']:
                    return todo
            elif not event_date and not todo['date']:
                # 둘 다 날짜가 없는 경우 제목만으로 매칭
                return todo
    return None

def create_calendar_event(service, todo: Dict[str, Any], calendar_id: str) -> bool:
    """캘린더에 새 이벤트를 생성하는 함수"""
    try:
        # 날짜가 있으면 해당 날짜에, 없으면 오늘에 일정 생성
        if todo['date']:
            start_date = datetime.strptime(todo['date'], '%Y-%m-%d')
            end_date = start_date + timedelta(hours=1)
        else:
            start_date = datetime.now()
            end_date = start_date + timedelta(hours=1)
        
        event = {
            'summary': f"📝 {todo['title']}",
            'description': f"파일: {todo['file_path']}\n라인: {todo['line_number']}",
            'start': {
                'dateTime': start_date.isoformat(),
                'timeZone': 'Asia/Seoul',
            },
            'end': {
                'dateTime': end_date.isoformat(),
                'timeZone': 'Asia/Seoul',
            },
            'colorId': '2'  # 빨간색 (미완료)
        }
        
        service.events().insert(calendarId=calendar_id, body=event).execute()
        return True
        
    except Exception as e:
        print(f"이벤트 생성 중 오류: {e}")
        return False

def update_calendar_event(service, existing_event: Dict[str, Any], todo: Dict[str, Any]) -> bool:
    """기존 캘린더 이벤트를 업데이트하는 함수"""
    try:
        # 완료 상태에 따라 색상 변경
        color_id = '10' if todo['status'] == 'done' else '2'  # 10=초록색(완료), 2=빨간색(미완료)
        
        # 이벤트 업데이트
        event = service.events().get(calendarId=CALENDAR_ID, eventId=existing_event['id']).execute()
        event['colorId'] = color_id
        
        # 완료된 경우 제목에 체크 표시 추가
        if todo['status'] == 'done':
            event['summary'] = f"✅ {todo['title']}"
        else:
            event['summary'] = f"📝 {todo['title']}"
        
        service.events().update(calendarId=CALENDAR_ID, eventId=existing_event['id'], body=event).execute()
        return True
        
    except Exception as e:
        print(f"이벤트 업데이트 중 오류: {e}")
        return False

def delete_calendar_event(service, event_id: str, calendar_id: str) -> bool:
    """캘린더 이벤트를 삭제하는 함수"""
    try:
        service.events().delete(calendarId=calendar_id, eventId=event_id).execute()
        return True
    except Exception as e:
        print(f"이벤트 삭제 중 오류: {e}")
        return False

def parse_markdown_todos(file_path: str) -> List[Dict[str, Any]]:
    """
    마크다운 파일에서 투두리스트 항목을 파싱하는 함수
    
    Args:
        file_path (str): 마크다운 파일 경로
        
    Returns:
        List[Dict[str, Any]]: 파싱된 투두 항목 리스트
        각 딕셔너리는 {'title': str, 'date': str|None, 'status': str} 형태
    """
    todos = []
    
    try:
        with open(file_path, 'r', encoding='utf-8') as file:
            content = file.read()
        
        lines = content.split('\n')
        
        for line_num, line in enumerate(lines, 1):
            line = line.strip()
            
            # 투두 항목 패턴 매칭: - [ ] 또는 - [x] 또는 * [ ] 또는 * [x]
            todo_pattern = r'^[-*]\s*\[([ x])\]\s*(.+)$'
            match = re.match(todo_pattern, line)
            
            if match:
                status_char = match.group(1)
                title = match.group(2).strip()
                
                # 상태 결정
                status = 'done' if status_char == 'x' else 'todo'
                
                # 날짜 추출
                date = extract_date_from_title(title)
                
                # 투두 항목 딕셔너리 생성
                todo_item = {
                    'title': title,
                    'date': date,
                    'status': status,
                    'line_number': line_num,
                    'file_path': file_path
                }
                
                todos.append(todo_item)
                print(f"파싱됨: [{status}] {title}" + (f" (날짜: {date})" if date else ""))
    
    except FileNotFoundError:
        print(f"파일을 찾을 수 없습니다: {file_path}")
    except Exception as e:
        print(f"파일 파싱 중 오류 발생 ({file_path}): {e}")
    
    return todos

def extract_date_from_title(title: str) -> Optional[str]:
    """
    제목에서 날짜 정보를 추출하는 함수
    
    Args:
        title (str): 투두 제목
        
    Returns:
        Optional[str]: YYYY-MM-DD 형식의 날짜 문자열 또는 None
    """
    # 현재 날짜 기준
    today = datetime.now()
    
    # 날짜 패턴들
    date_patterns = [
        # YYYY-MM-DD 형식
        (r'(\d{4}-\d{2}-\d{2})', lambda m: m.group(1)),
        
        # MM/DD 형식 (올해 기준)
        (r'(\d{1,2}/\d{1,2})', lambda m: f"{today.year}-{m.group(1).replace('/', '-').zfill(5)}"),
        
        # MM-DD 형식 (올해 기준)
        (r'(\d{1,2}-\d{1,2})', lambda m: f"{today.year}-{m.group(1).zfill(5)}"),
        
        # 상대적 날짜 표현
        (r'오늘', lambda m: today.strftime('%Y-%m-%d')),
        (r'내일', lambda m: (today + timedelta(days=1)).strftime('%Y-%m-%d')),
        (r'모레', lambda m: (today + timedelta(days=2)).strftime('%Y-%m-%d')),
        (r'어제', lambda m: (today - timedelta(days=1)).strftime('%Y-%m-%d')),
        
        # 요일 표현 (이번 주 기준)
        (r'월요일', lambda m: get_next_weekday(today, 0).strftime('%Y-%m-%d')),
        (r'화요일', lambda m: get_next_weekday(today, 1).strftime('%Y-%m-%d')),
        (r'수요일', lambda m: get_next_weekday(today, 2).strftime('%Y-%m-%d')),
        (r'목요일', lambda m: get_next_weekday(today, 3).strftime('%Y-%m-%d')),
        (r'금요일', lambda m: get_next_weekday(today, 4).strftime('%Y-%m-%d')),
        (r'토요일', lambda m: get_next_weekday(today, 5).strftime('%Y-%m-%d')),
        (r'일요일', lambda m: get_next_weekday(today, 6).strftime('%Y-%m-%d')),
        
        # 숫자 + 일/날/일후 등
        (r'(\d+)일(?:후|뒤)', lambda m: (today + timedelta(days=int(m.group(1)))).strftime('%Y-%m-%d')),
        (r'(\d+)일(?:전|앞)', lambda m: (today - timedelta(days=int(m.group(1)))).strftime('%Y-%m-%d')),
    ]
    
    for pattern, formatter in date_patterns:
        match = re.search(pattern, title)
        if match:
            try:
                return formatter(match)
            except (ValueError, AttributeError):
                continue
    
    return None

def get_next_weekday(current_date: datetime, target_weekday: int) -> datetime:
    """
    현재 날짜에서 다음 특정 요일을 찾는 함수
    
    Args:
        current_date (datetime): 현재 날짜
        target_weekday (int): 목표 요일 (0=월요일, 6=일요일)
        
    Returns:
        datetime: 다음 목표 요일의 날짜
    """
    days_ahead = target_weekday - current_date.weekday()
    if days_ahead <= 0:  # 목표 요일이 이미 지났거나 오늘인 경우
        days_ahead += 7
    return current_date + timedelta(days=days_ahead)

class TodoCalendarSync:
    """투두리스트와 구글 캘린더를 동기화하는 클래스"""
    
    def __init__(self):
        self.service = None
    
    def parse_markdown_todo(self, file_path: str) -> List[Dict[str, Any]]:
        """마크다운 파일에서 투두 항목을 파싱 (기존 호환성을 위한 래퍼)"""
        return parse_markdown_todos(file_path)
    
    def sync_to_calendar(self, file_path: str):
        """투두 항목들을 구글 캘린더에 동기화 (기존 호환성을 위한 래퍼)"""
        return sync_to_google_calendar(file_path, self.service)

class MarkdownEventHandler(FileSystemEventHandler):
    """
    마크다운 파일 변경을 감지하고 구글 캘린더와 동기화하는 이벤트 핸들러
    """
    
    def __init__(self, calendar_service, initial_synced_files=None, gui_app=None):
        """
        이벤트 핸들러 초기화
        
        Args:
            calendar_service: 구글 캘린더 서비스 객체
            initial_synced_files: 초기 동기화된 파일 목록 (중복 방지용)
            gui_app: GUI 앱 객체 (로그 출력용)
        """
        self.calendar_service = calendar_service
        self.last_modified = {}  # 파일별 마지막 수정 시간 추적
        self.sync_delay = 2  # 동기화 지연 시간 (초)
        self.initial_synced_files = set(initial_synced_files) if initial_synced_files else set()
        self.start_time = datetime.now()  # 핸들러 시작 시간
        self.gui_app = gui_app  # GUI 앱 참조
        
    def on_modified(self, event):
        """
        파일이 수정되었을 때 호출되는 메서드
        
        Args:
            event: FileSystemEvent 객체
        """
        if event.is_directory:
            return
        
        file_path = event.src_path
        
        # 마크다운 파일인지 확인
        if not file_path.endswith('.md'):
            return
        
        # 파일이 실제로 존재하는지 확인
        if not os.path.exists(file_path):
            return
        
        # 초기 동기화된 파일이고 시작 후 5초 이내인 경우 스킵 (중복 방지)
        current_time = datetime.now()
        if file_path in self.initial_synced_files:
            if (current_time - self.start_time).total_seconds() < 5:
                message = f"⏭️ 초기 동기화된 파일 스킵: {os.path.basename(file_path)}"
                if self.gui_app:
                    self.gui_app.log_message(message)
                else:
                    print(message)
                return
        
        # 중복 이벤트 방지 (같은 파일이 짧은 시간 내에 여러 번 수정되는 경우)
        current_timestamp = current_time.timestamp()
        if file_path in self.last_modified:
            if current_timestamp - self.last_modified[file_path] < self.sync_delay:
                return
        
        self.last_modified[file_path] = current_timestamp
        
        message1 = f"📝 마크다운 파일 변경 감지: {file_path}"
        message2 = f"⏰ 감지 시간: {current_time.strftime('%Y-%m-%d %H:%M:%S')}"
        
        if self.gui_app:
            self.gui_app.log_message(message1)
            self.gui_app.log_message(message2)
        else:
            print(f"\n{message1}")
            print(message2)
        
        # 동기화 실행
        try:
            sync_result = sync_to_google_calendar(file_path, self.calendar_service)
            if sync_result['success']:
                message = f"✅ 동기화 완료: {os.path.basename(file_path)}"
                if self.gui_app:
                    self.gui_app.log_message(message)
                else:
                    print(message)
            else:
                message = f"❌ 동기화 실패: {os.path.basename(file_path)} - {sync_result.get('error', 'Unknown error')}"
                if self.gui_app:
                    self.gui_app.log_message(message)
                else:
                    print(message)
        except Exception as e:
            message = f"❌ 동기화 중 오류 발생: {e}"
            if self.gui_app:
                self.gui_app.log_message(message)
            else:
                print(message)
    
    def on_created(self, event):
        """
        새 파일이 생성되었을 때 호출되는 메서드
        
        Args:
            event: FileSystemEvent 객체
        """
        if event.is_directory:
            return
        
        file_path = event.src_path
        
        # 마크다운 파일인지 확인
        if not file_path.endswith('.md'):
            return
        
        message1 = f"📄 새 마크다운 파일 생성: {file_path}"
        message2 = f"⏰ 생성 시간: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        
        if self.gui_app:
            self.gui_app.log_message(message1)
            self.gui_app.log_message(message2)
        else:
            print(f"\n{message1}")
            print(message2)
        
        # 새 파일도 동기화
        try:
            sync_result = sync_to_google_calendar(file_path, self.calendar_service)
            if sync_result['success']:
                message = f"✅ 새 파일 동기화 완료: {os.path.basename(file_path)}"
                if self.gui_app:
                    self.gui_app.log_message(message)
                else:
                    print(message)
            else:
                message = f"❌ 새 파일 동기화 실패: {os.path.basename(file_path)} - {sync_result.get('error', 'Unknown error')}"
                if self.gui_app:
                    self.gui_app.log_message(message)
                else:
                    print(message)
        except Exception as e:
            message = f"❌ 새 파일 동기화 중 오류 발생: {e}"
            if self.gui_app:
                self.gui_app.log_message(message)
            else:
                print(message)
    
    def on_deleted(self, event):
        """
        파일이 삭제되었을 때 호출되는 메서드
        
        Args:
            event: FileSystemEvent 객체
        """
        if event.is_directory:
            return
        
        file_path = event.src_path
        
        # 마크다운 파일인지 확인
        if not file_path.endswith('.md'):
            return
        
        message1 = f"🗑️ 마크다운 파일 삭제: {file_path}"
        message2 = f"⏰ 삭제 시간: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        
        if self.gui_app:
            self.gui_app.log_message(message1)
            self.gui_app.log_message(message2)
        else:
            print(f"\n{message1}")
            print(message2)
        
        # 삭제된 파일과 관련된 캘린더 이벤트 정리
        try:
            self._cleanup_deleted_file_events(file_path)
        except Exception as e:
            message = f"❌ 삭제된 파일 이벤트 정리 중 오류 발생: {e}"
            if self.gui_app:
                self.gui_app.log_message(message)
            else:
                print(message)
    
    def _cleanup_deleted_file_events(self, deleted_file_path):
        """
        삭제된 파일과 관련된 캘린더 이벤트를 정리하는 메서드
        
        Args:
            deleted_file_path (str): 삭제된 파일 경로
        """
        try:
            # 캘린더에서 해당 파일과 관련된 이벤트 찾기
            events = get_calendar_events(self.calendar_service, CALENDAR_ID)
            file_events = [event for event in events if event['file_path'] == deleted_file_path]
            
            # 관련 이벤트들 삭제
            for event in file_events:
                if delete_calendar_event(self.calendar_service, event['id'], CALENDAR_ID):
                    message = f"🗑️ 관련 이벤트 삭제: {event['original_title']}"
                    if self.gui_app:
                        self.gui_app.log_message(message)
                    else:
                        print(message)
            
            if file_events:
                message = f"✅ {len(file_events)}개의 관련 이벤트가 정리되었습니다."
                if self.gui_app:
                    self.gui_app.log_message(message)
                else:
                    print(message)
            else:
                message = "ℹ️ 삭제할 관련 이벤트가 없습니다."
                if self.gui_app:
                    self.gui_app.log_message(message)
                else:
                    print(message)
                
        except Exception as e:
            message = f"❌ 이벤트 정리 중 오류: {e}"
            if self.gui_app:
                self.gui_app.log_message(message)
            else:
                print(message)

def scan_and_sync_existing_files(service, folder_path: str) -> tuple[Dict[str, int], List[str]]:
    """
    기존 마크다운 파일들을 스캔하고 초기 동기화를 수행하는 함수
    
    Args:
        service: 구글 캘린더 서비스 객체
        folder_path (str): 스캔할 폴더 경로
        
    Returns:
        tuple: (동기화 결과 통계, 동기화된 파일 목록)
    """
    print("\n🔍 기존 마크다운 파일 스캔 중...")
    
    # 마크다운 파일 찾기
    markdown_files = []
    for root, dirs, files in os.walk(folder_path):
        for file in files:
            if file.endswith('.md'):
                markdown_files.append(os.path.join(root, file))
    
    if not markdown_files:
        print("ℹ️ 스캔할 마크다운 파일이 없습니다.")
        return {'total_files': 0, 'synced_files': 0, 'failed_files': 0, 'total_todos': 0, 'added': 0, 'updated': 0, 'deleted': 0}, []
    
    print(f"📄 {len(markdown_files)}개의 마크다운 파일을 찾았습니다.")
    
    # 각 파일에 대해 동기화 수행
    total_stats = {'total_files': len(markdown_files), 'synced_files': 0, 'failed_files': 0, 'total_todos': 0, 'added': 0, 'updated': 0, 'deleted': 0}
    synced_files = []
    
    for i, file_path in enumerate(markdown_files, 1):
        print(f"\n📝 [{i}/{len(markdown_files)}] 처리 중: {os.path.basename(file_path)}")
        
        try:
            # 동기화 수행
            sync_result = sync_to_google_calendar(file_path, service)
            
            if sync_result['success']:
                total_stats['synced_files'] += 1
                total_stats['total_todos'] += sync_result['todos_found']
                total_stats['added'] += sync_result['added']
                total_stats['updated'] += sync_result['updated']
                total_stats['deleted'] += sync_result['deleted']
                synced_files.append(file_path)  # 동기화된 파일 목록에 추가
                print(f"   ✅ 동기화 완료")
            else:
                total_stats['failed_files'] += 1
                print(f"   ❌ 동기화 실패: {sync_result.get('error', 'Unknown error')}")
                
        except Exception as e:
            total_stats['failed_files'] += 1
            print(f"   ❌ 처리 중 오류 발생: {e}")
    
    return total_stats, synced_files

def print_initial_sync_report(stats: Dict[str, int]):
    """초기 동기화 결과 리포트를 출력하는 함수"""
    print("\n" + "=" * 60)
    print("📊 초기 동기화 완료 리포트")
    print("=" * 60)
    print(f"📁 총 스캔 파일 수: {stats['total_files']}개")
    print(f"✅ 성공적으로 동기화된 파일: {stats['synced_files']}개")
    print(f"❌ 동기화 실패한 파일: {stats['failed_files']}개")
    print(f"📋 총 발견된 투두 항목: {stats['total_todos']}개")
    print(f"➕ 새로 추가된 이벤트: {stats['added']}개")
    print(f"🔄 업데이트된 이벤트: {stats['updated']}개")
    print(f"🗑️ 삭제된 이벤트: {stats['deleted']}개")
    
    if stats['total_files'] > 0:
        success_rate = (stats['synced_files'] / stats['total_files']) * 100
        print(f"📈 파일 동기화 성공률: {success_rate:.1f}%")
    
    if stats['total_todos'] > 0:
        total_changes = stats['added'] + stats['updated'] + stats['deleted']
        print(f"📊 총 변경사항: {total_changes}개")
    
    print("=" * 60)

# 기존 호환성을 위한 별칭
TodoFileHandler = MarkdownEventHandler

class TodoSyncGUI:
    """투두 동기화 프로그램의 GUI 클래스"""
    
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Google Calendar Todo Sync")
        self.root.geometry("800x600")
        self.root.resizable(True, True)
        
        # 프로그램 상태 변수
        self.service = None
        self.observer = None
        self.is_running = False
        self.config = load_config()
        
        # GUI 구성 요소 생성
        self.create_widgets()
        self.load_settings()
        
        # 파일 목록 초기화
        self.refresh_file_list()
        
        # 창 닫기 이벤트 처리
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        
        # 키보드 단축키 설정
        self.setup_shortcuts()
    
    def create_widgets(self):
        """GUI 위젯들을 생성하는 메서드"""
        # 메인 프레임
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # 제목
        title_label = ttk.Label(main_frame, text="Google Calendar Todo Sync", font=("Arial", 16, "bold"))
        title_label.grid(row=0, column=0, columnspan=3, pady=(0, 20))
        
        # 탭 컨트롤 생성
        self.notebook = ttk.Notebook(main_frame)
        self.notebook.grid(row=1, column=0, columnspan=3, sticky=(tk.W, tk.E, tk.N, tk.S), pady=(0, 10))
        
        # 설정 탭
        self.settings_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.settings_frame, text="설정")
        
        # 에디터 탭
        self.editor_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.editor_frame, text="마크다운 에디터")
        
        # 로그 탭
        self.log_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.log_frame, text="로그")
        
        # 각 탭의 내용 생성
        self.create_settings_tab()
        self.create_editor_tab()
        self.create_log_tab()
        
        # 컨트롤 프레임 (탭 외부)
        control_frame = ttk.Frame(main_frame)
        control_frame.grid(row=2, column=0, columnspan=3, pady=(0, 10))
        
        # 시작/중지 버튼
        self.start_button = ttk.Button(control_frame, text="시작", command=self.start_sync)
        self.start_button.grid(row=0, column=0, padx=(0, 5))
        
        self.stop_button = ttk.Button(control_frame, text="중지", command=self.stop_sync, state="disabled")
        self.stop_button.grid(row=0, column=1, padx=(5, 0))
        
        # 상태 표시
        self.status_var = tk.StringVar(value="대기 중")
        status_label = ttk.Label(control_frame, textvariable=self.status_var)
        status_label.grid(row=0, column=2, padx=(20, 0))
        
        # 그리드 가중치 설정
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(1, weight=1)
    
    def create_settings_tab(self):
        """설정 탭의 내용을 생성하는 메서드"""
        # 설정 프레임
        settings_frame = ttk.LabelFrame(self.settings_frame, text="설정", padding="10")
        settings_frame.grid(row=0, column=0, sticky=(tk.W, tk.E), pady=(0, 10))
        
        # 감시 폴더 설정
        ttk.Label(settings_frame, text="감시 폴더:").grid(row=0, column=0, sticky=tk.W, pady=2)
        self.folder_var = tk.StringVar()
        folder_entry = ttk.Entry(settings_frame, textvariable=self.folder_var, width=50)
        folder_entry.grid(row=0, column=1, sticky=(tk.W, tk.E), padx=(5, 5), pady=2)
        ttk.Button(settings_frame, text="찾아보기", command=self.browse_folder).grid(row=0, column=2, pady=2)
        
        # 캘린더 ID 설정
        ttk.Label(settings_frame, text="캘린더 ID:").grid(row=1, column=0, sticky=tk.W, pady=2)
        self.calendar_var = tk.StringVar()
        calendar_entry = ttk.Entry(settings_frame, textvariable=self.calendar_var, width=50)
        calendar_entry.grid(row=1, column=1, sticky=(tk.W, tk.E), padx=(5, 5), pady=2)
        
        # 인증 파일 설정
        ttk.Label(settings_frame, text="인증 파일:").grid(row=2, column=0, sticky=tk.W, pady=2)
        self.credentials_var = tk.StringVar()
        credentials_entry = ttk.Entry(settings_frame, textvariable=self.credentials_var, width=50)
        credentials_entry.grid(row=2, column=1, sticky=(tk.W, tk.E), padx=(5, 5), pady=2)
        ttk.Button(settings_frame, text="찾아보기", command=self.browse_credentials).grid(row=2, column=2, pady=2)
        
        # 설정 저장 버튼
        ttk.Button(settings_frame, text="설정 저장", command=self.save_settings).grid(row=3, column=0, columnspan=3, pady=(10, 0))
        
        # 그리드 가중치 설정
        settings_frame.columnconfigure(1, weight=1)
        self.settings_frame.columnconfigure(0, weight=1)
        self.settings_frame.rowconfigure(0, weight=1)
    
    def create_editor_tab(self):
        """에디터 탭의 내용을 생성하는 메서드"""
        # 상단 컨트롤 프레임
        editor_control_frame = ttk.Frame(self.editor_frame)
        editor_control_frame.grid(row=0, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(0, 10))
        
        # 파일 목록 프레임
        file_frame = ttk.LabelFrame(self.editor_frame, text="파일 목록", padding="5")
        file_frame.grid(row=1, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), padx=(0, 5))
        
        # 파일 목록 트리뷰
        self.file_tree = ttk.Treeview(file_frame, height=15)
        self.file_tree.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # 파일 목록 스크롤바
        file_scrollbar = ttk.Scrollbar(file_frame, orient="vertical", command=self.file_tree.yview)
        file_scrollbar.grid(row=0, column=1, sticky=(tk.N, tk.S))
        self.file_tree.configure(yscrollcommand=file_scrollbar.set)
        
        # 파일 목록 바인딩
        self.file_tree.bind("<Double-1>", self.on_file_double_click)
        
        # 에디터 프레임
        editor_content_frame = ttk.LabelFrame(self.editor_frame, text="마크다운 에디터", padding="5")
        editor_content_frame.grid(row=1, column=1, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # 에디터 컨트롤 버튼들
        button_frame = ttk.Frame(editor_content_frame)
        button_frame.grid(row=0, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(0, 5))
        
        ttk.Button(button_frame, text="새 파일", command=self.new_file).grid(row=0, column=0, padx=(0, 5))
        ttk.Button(button_frame, text="열기", command=self.open_file).grid(row=0, column=1, padx=(0, 5))
        ttk.Button(button_frame, text="저장", command=self.save_file).grid(row=0, column=2, padx=(0, 5))
        ttk.Button(button_frame, text="새로고침", command=self.refresh_file_list).grid(row=0, column=3, padx=(0, 5))
        ttk.Button(button_frame, text="미리보기", command=self.toggle_preview).grid(row=0, column=4, padx=(0, 5))
        
        # 에디터 텍스트 위젯
        self.editor_text = scrolledtext.ScrolledText(editor_content_frame, height=15, width=60, wrap=tk.WORD)
        self.editor_text.grid(row=1, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # 현재 파일 경로 표시
        self.current_file_var = tk.StringVar(value="파일을 선택하세요")
        current_file_label = ttk.Label(editor_content_frame, textvariable=self.current_file_var, relief="sunken")
        current_file_label.grid(row=2, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(5, 0))
        
        # 에디터 텍스트 변경 감지
        self.editor_text.bind("<KeyRelease>", self.on_editor_text_change)
        self.editor_text.bind("<Button-1>", self.on_editor_text_change)
        
        # 그리드 가중치 설정
        file_frame.columnconfigure(0, weight=1)
        file_frame.rowconfigure(0, weight=1)
        editor_content_frame.columnconfigure(0, weight=1)
        editor_content_frame.rowconfigure(1, weight=1)
        self.editor_frame.columnconfigure(0, weight=1)
        self.editor_frame.columnconfigure(1, weight=2)
        self.editor_frame.rowconfigure(1, weight=1)
        
        # 현재 열린 파일 경로
        self.current_file_path = None
        self.file_modified = False
        
        # 미리보기 관련 변수
        self.preview_mode = False
        self.preview_text = None
    
    def create_log_tab(self):
        """로그 탭의 내용을 생성하는 메서드"""
        # 로그 프레임
        log_frame = ttk.LabelFrame(self.log_frame, text="로그", padding="5")
        log_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # 로그 텍스트 위젯
        self.log_text = scrolledtext.ScrolledText(log_frame, height=20, width=80)
        self.log_text.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # 로그 컨트롤 버튼들
        log_control_frame = ttk.Frame(log_frame)
        log_control_frame.grid(row=1, column=0, sticky=(tk.W, tk.E), pady=(5, 0))
        
        ttk.Button(log_control_frame, text="로그 지우기", command=self.clear_log).grid(row=0, column=0, padx=(0, 5))
        ttk.Button(log_control_frame, text="로그 저장", command=self.save_log).grid(row=0, column=1, padx=(0, 5))
        
        # 그리드 가중치 설정
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.log_frame.columnconfigure(0, weight=1)
        self.log_frame.rowconfigure(0, weight=1)
    
    def load_settings(self):
        """설정을 GUI에 로드하는 메서드"""
        self.folder_var.set(self.config.get("watch_folder_path", ""))
        self.calendar_var.set(self.config.get("calendar_id", ""))
        self.credentials_var.set(self.config.get("credentials_file", ""))
    
    def save_settings(self):
        """GUI 설정을 저장하는 메서드"""
        self.config["watch_folder_path"] = self.folder_var.get()
        self.config["calendar_id"] = self.calendar_var.get()
        self.config["credentials_file"] = self.credentials_var.get()
        
        if save_config(self.config):
            self.log_message("설정이 저장되었습니다.")
            # 전역 변수 업데이트
            global WATCH_FOLDER_PATH, CALENDAR_ID, CREDENTIALS_FILE
            WATCH_FOLDER_PATH = self.config["watch_folder_path"]
            CALENDAR_ID = self.config["calendar_id"]
            CREDENTIALS_FILE = self.config["credentials_file"]
        else:
            self.log_message("설정 저장에 실패했습니다.")
    
    def browse_folder(self):
        """폴더 선택 대화상자를 여는 메서드"""
        folder = filedialog.askdirectory(initialdir=self.folder_var.get())
        if folder:
            self.folder_var.set(folder)
    
    def browse_credentials(self):
        """인증 파일 선택 대화상자를 여는 메서드"""
        file = filedialog.askopenfilename(
            title="Google API 인증 파일 선택",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
            initialdir=os.path.dirname(self.credentials_var.get()) if self.credentials_var.get() else "."
        )
        if file:
            self.credentials_var.set(file)
    
    def log_message(self, message):
        """로그 메시지를 추가하는 메서드"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        log_entry = f"[{timestamp}] {message}\n"
        
        self.log_text.insert(tk.END, log_entry)
        self.log_text.see(tk.END)
        self.root.update_idletasks()
    
    # 에디터 관련 메서드들
    def refresh_file_list(self):
        """파일 목록을 새로고침하는 메서드"""
        if not WATCH_FOLDER_PATH or not os.path.exists(WATCH_FOLDER_PATH):
            self.log_message("감시 폴더가 설정되지 않았거나 존재하지 않습니다.")
            return
        
        # 기존 항목 삭제
        for item in self.file_tree.get_children():
            self.file_tree.delete(item)
        
        # 마크다운 파일 찾기
        markdown_files = []
        for root, dirs, files in os.walk(WATCH_FOLDER_PATH):
            for file in files:
                if file.endswith('.md'):
                    full_path = os.path.join(root, file)
                    relative_path = os.path.relpath(full_path, WATCH_FOLDER_PATH)
                    markdown_files.append((full_path, relative_path))
        
        # 파일 목록에 추가
        for full_path, relative_path in sorted(markdown_files):
            self.file_tree.insert("", "end", text=relative_path, values=(full_path,))
        
        self.log_message(f"파일 목록을 새로고침했습니다. {len(markdown_files)}개의 마크다운 파일을 찾았습니다.")
    
    def on_file_double_click(self, event):
        """파일을 더블클릭했을 때 호출되는 메서드"""
        selection = self.file_tree.selection()
        if selection:
            item = self.file_tree.item(selection[0])
            file_path = item['values'][0]
            self.open_file_by_path(file_path)
    
    def new_file(self):
        """새 파일을 생성하는 메서드"""
        if self.file_modified:
            if not self.save_current_file():
                return
        
        # 새 파일 이름 입력 받기
        from tkinter import simpledialog
        filename = simpledialog.askstring("새 파일", "파일 이름을 입력하세요 (확장자 .md는 자동 추가):")
        if not filename:
            return
        
        if not filename.endswith('.md'):
            filename += '.md'
        
        new_file_path = os.path.join(WATCH_FOLDER_PATH, filename)
        
        # 파일이 이미 존재하는지 확인
        if os.path.exists(new_file_path):
            if not messagebox.askyesno("파일 존재", f"'{filename}' 파일이 이미 존재합니다. 덮어쓰시겠습니까?"):
                return
        
        try:
            # 새 파일 생성
            with open(new_file_path, 'w', encoding='utf-8') as f:
                f.write("# 새 투두리스트\n\n- [ ] 첫 번째 할 일\n- [ ] 두 번째 할 일\n")
            
            self.current_file_path = new_file_path
            self.editor_text.delete(1.0, tk.END)
            self.editor_text.insert(1.0, "# 새 투두리스트\n\n- [ ] 첫 번째 할 일\n- [ ] 두 번째 할 일\n")
            self.current_file_var.set(os.path.basename(new_file_path))
            self.file_modified = False
            
            # 파일 목록 새로고침
            self.refresh_file_list()
            self.log_message(f"새 파일을 생성했습니다: {filename}")
            
        except Exception as e:
            messagebox.showerror("오류", f"파일 생성 중 오류가 발생했습니다: {e}")
    
    def open_file(self):
        """파일을 열기 위한 대화상자를 여는 메서드"""
        if self.file_modified:
            if not self.save_current_file():
                return
        
        file_path = filedialog.askopenfilename(
            title="마크다운 파일 열기",
            filetypes=[("Markdown files", "*.md"), ("All files", "*.*")],
            initialdir=WATCH_FOLDER_PATH if WATCH_FOLDER_PATH else "."
        )
        
        if file_path:
            self.open_file_by_path(file_path)
    
    def open_file_by_path(self, file_path):
        """지정된 경로의 파일을 여는 메서드"""
        if self.file_modified:
            if not self.save_current_file():
                return
        
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            self.current_file_path = file_path
            self.editor_text.delete(1.0, tk.END)
            self.editor_text.insert(1.0, content)
            self.current_file_var.set(os.path.basename(file_path))
            self.file_modified = False
            
            self.log_message(f"파일을 열었습니다: {os.path.basename(file_path)}")
            
        except Exception as e:
            messagebox.showerror("오류", f"파일 열기 중 오류가 발생했습니다: {e}")
    
    def save_file(self):
        """현재 파일을 저장하는 메서드"""
        if not self.current_file_path:
            self.save_file_as()
        else:
            self.save_current_file()
    
    def save_file_as(self):
        """다른 이름으로 저장하는 메서드"""
        file_path = filedialog.asksaveasfilename(
            title="마크다운 파일 저장",
            defaultextension=".md",
            filetypes=[("Markdown files", "*.md"), ("All files", "*.*")],
            initialdir=WATCH_FOLDER_PATH if WATCH_FOLDER_PATH else "."
        )
        
        if file_path:
            self.current_file_path = file_path
            self.save_current_file()
            self.current_file_var.set(os.path.basename(file_path))
            self.refresh_file_list()
    
    def save_current_file(self):
        """현재 파일을 저장하는 메서드"""
        if not self.current_file_path:
            return False
        
        try:
            content = self.editor_text.get(1.0, tk.END)
            with open(self.current_file_path, 'w', encoding='utf-8') as f:
                f.write(content)
            
            self.file_modified = False
            self.log_message(f"파일을 저장했습니다: {os.path.basename(self.current_file_path)}")
            return True
            
        except Exception as e:
            messagebox.showerror("오류", f"파일 저장 중 오류가 발생했습니다: {e}")
            return False
    
    def on_editor_text_change(self, event=None):
        """에디터 텍스트가 변경되었을 때 호출되는 메서드"""
        if self.current_file_path:
            self.file_modified = True
            # 제목에 * 표시 추가
            filename = os.path.basename(self.current_file_path)
            if not filename.endswith('*'):
                self.current_file_var.set(filename + ' *')
    
    def clear_log(self):
        """로그를 지우는 메서드"""
        self.log_text.delete(1.0, tk.END)
    
    def save_log(self):
        """로그를 파일로 저장하는 메서드"""
        log_content = self.log_text.get(1.0, tk.END)
        if not log_content.strip():
            messagebox.showwarning("경고", "저장할 로그가 없습니다.")
            return
        
        file_path = filedialog.asksaveasfilename(
            title="로그 저장",
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
        )
        
        if file_path:
            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write(log_content)
                self.log_message(f"로그를 저장했습니다: {os.path.basename(file_path)}")
            except Exception as e:
                messagebox.showerror("오류", f"로그 저장 중 오류가 발생했습니다: {e}")
    
    def toggle_preview(self):
        """미리보기 모드를 토글하는 메서드"""
        if not self.preview_mode:
            self.show_preview()
        else:
            self.hide_preview()
    
    def show_preview(self):
        """미리보기를 표시하는 메서드"""
        if not self.current_file_path:
            messagebox.showwarning("경고", "미리보기할 파일이 없습니다.")
            return
        
        try:
            # 마크다운을 HTML로 변환
            markdown_content = self.editor_text.get(1.0, tk.END)
            html_content = markdown.markdown(markdown_content, extensions=['tables', 'fenced_code'])
            
            # HTML 래퍼 추가
            full_html = f"""
            <!DOCTYPE html>
            <html>
            <head>
                <meta charset="utf-8">
                <style>
                    body {{ font-family: Arial, sans-serif; margin: 20px; line-height: 1.6; }}
                    h1, h2, h3, h4, h5, h6 {{ color: #333; }}
                    code {{ background-color: #f4f4f4; padding: 2px 4px; border-radius: 3px; }}
                    pre {{ background-color: #f4f4f4; padding: 10px; border-radius: 5px; overflow-x: auto; }}
                    blockquote {{ border-left: 4px solid #ddd; margin: 0; padding-left: 20px; }}
                    ul, ol {{ padding-left: 20px; }}
                    li {{ margin: 5px 0; }}
                    input[type="checkbox"] {{ margin-right: 8px; }}
                </style>
            </head>
            <body>
                {html_content}
            </body>
            </html>
            """
            
            # 미리보기 창 생성
            self.preview_window = tk.Toplevel(self.root)
            self.preview_window.title(f"미리보기 - {os.path.basename(self.current_file_path)}")
            self.preview_window.geometry("800x600")
            
            # 웹뷰 프레임
            web_frame = ttk.Frame(self.preview_window)
            web_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
            
            # HTML 내용을 텍스트 위젯에 표시 (간단한 구현)
            self.preview_text = scrolledtext.ScrolledText(web_frame, wrap=tk.WORD)
            self.preview_text.pack(fill=tk.BOTH, expand=True)
            
            # HTML을 텍스트로 변환하여 표시 (실제로는 웹뷰가 필요하지만 간단히 구현)
            import re
            # HTML 태그 제거하고 텍스트만 추출
            text_content = re.sub(r'<[^>]+>', '', html_content)
            self.preview_text.insert(1.0, text_content)
            self.preview_text.config(state=tk.DISABLED)
            
            # 닫기 버튼
            ttk.Button(web_frame, text="닫기", command=self.hide_preview).pack(pady=(10, 0))
            
            self.preview_mode = True
            self.log_message("미리보기를 표시했습니다.")
            
        except Exception as e:
            messagebox.showerror("오류", f"미리보기 생성 중 오류가 발생했습니다: {e}")
    
    def hide_preview(self):
        """미리보기를 숨기는 메서드"""
        if hasattr(self, 'preview_window') and self.preview_window:
            self.preview_window.destroy()
            self.preview_window = None
        self.preview_mode = False
        self.log_message("미리보기를 닫았습니다.")
    
    def setup_shortcuts(self):
        """키보드 단축키를 설정하는 메서드"""
        # Ctrl+S: 저장
        self.root.bind('<Control-s>', lambda e: self.save_file())
        
        # Ctrl+O: 열기
        self.root.bind('<Control-o>', lambda e: self.open_file())
        
        # Ctrl+N: 새 파일
        self.root.bind('<Control-n>', lambda e: self.new_file())
        
        # Ctrl+R: 새로고침
        self.root.bind('<Control-r>', lambda e: self.refresh_file_list())
        
        # F5: 새로고침
        self.root.bind('<F5>', lambda e: self.refresh_file_list())
        
        # Ctrl+P: 미리보기
        self.root.bind('<Control-p>', lambda e: self.toggle_preview())
    
    def start_sync(self):
        """동기화를 시작하는 메서드"""
        if self.is_running:
            return
        
        # 설정 저장
        self.save_settings()
        
        # 폴더 경로 확인
        if not os.path.exists(WATCH_FOLDER_PATH):
            messagebox.showerror("오류", f"폴더를 찾을 수 없습니다: {WATCH_FOLDER_PATH}")
            return
        
        # 인증 파일 확인
        if not os.path.exists(CREDENTIALS_FILE):
            messagebox.showerror("오류", f"인증 파일을 찾을 수 없습니다: {CREDENTIALS_FILE}")
            return
        
        # 별도 스레드에서 동기화 시작
        self.sync_thread = threading.Thread(target=self._run_sync, daemon=True)
        self.sync_thread.start()
    
    def _run_sync(self):
        """실제 동기화를 실행하는 메서드 (별도 스레드에서 실행)"""
        try:
            self.is_running = True
            self.start_button.config(state="disabled")
            self.stop_button.config(state="normal")
            self.status_var.set("인증 중...")
            
            # 구글 캘린더 인증
            self.log_message("구글 캘린더 인증 중...")
            self.service = authenticate_google_calendar()
            if not self.service:
                self.log_message("구글 캘린더 인증에 실패했습니다.")
                self.status_var.set("인증 실패")
                return
            
            self.log_message("구글 캘린더 인증 성공!")
            self.status_var.set("초기 동기화 중...")
            
            # 기존 파일들에 대한 초기 동기화
            self.log_message("기존 파일들에 대한 초기 동기화를 시작합니다...")
            initial_stats, synced_files = scan_and_sync_existing_files(self.service, WATCH_FOLDER_PATH)
            
            # 초기 동기화 결과 로그
            self.log_message(f"초기 동기화 완료: {initial_stats['synced_files']}개 파일 처리")
            self.log_message(f"추가: {initial_stats['added']}개, 수정: {initial_stats['updated']}개, 삭제: {initial_stats['deleted']}개")
    
    # 파일 시스템 감시자 설정
            self.log_message("파일 감시자 설정 중...")
            event_handler = MarkdownEventHandler(self.service, synced_files, self)
            self.observer = Observer()
            self.observer.schedule(event_handler, WATCH_FOLDER_PATH, recursive=True)
    
            # 감시 시작
            self.observer.start()
            self.log_message(f"폴더 감시 시작: {WATCH_FOLDER_PATH}")
            self.status_var.set("실행 중")
            
            # 무한 루프로 프로그램 실행 유지
            while self.is_running:
                time.sleep(1)
                
        except Exception as e:
            self.log_message(f"동기화 중 오류 발생: {e}")
            self.status_var.set("오류 발생")
        finally:
            self.is_running = False
            self.start_button.config(state="normal")
            self.stop_button.config(state="disabled")
    
    def stop_sync(self):
        """동기화를 중지하는 메서드"""
        self.log_message("동기화 중지 중...")
        self.is_running = False
        
        if self.observer:
            self.observer.stop()
            self.observer.join()
            self.observer = None
        
        self.status_var.set("중지됨")
        self.log_message("동기화가 중지되었습니다.")
    
    def on_closing(self):
        """창 닫기 이벤트 처리"""
        if self.file_modified:
            if messagebox.askyesno("저장 확인", "수정된 파일이 있습니다. 저장하시겠습니까?"):
                if not self.save_current_file():
                    return  # 저장 실패 시 창 닫기 취소
        
        if self.is_running:
            self.stop_sync()
        self.root.destroy()
    
    def run(self):
        """GUI를 실행하는 메서드"""
        self.root.mainloop()

def main():
    """메인 함수"""
    # GUI 모드로 실행
    run_gui_mode()

def run_gui_mode():
    """GUI 모드로 실행하는 함수"""
    try:
        app = TodoSyncGUI()
        app.run()
    except Exception as e:
        print(f"GUI 실행 중 오류 발생: {e}")
        print("프로그램을 다시 실행해주세요.")

if __name__ == "__main__":
    main()
