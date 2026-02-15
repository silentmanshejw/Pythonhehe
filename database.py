import sqlite3
import threading
import time
import os
from datetime import datetime, timedelta
from typing import Optional, Dict, List, Tuple

class Database:
    def __init__(self, db_name: str = "bombing_bot.db"):
        # Use Railway's data directory if available
        if os.environ.get('RAILWAY_VOLUME_MOUNT_PATH'):
            db_path = os.path.join(os.environ['RAILWAY_VOLUME_MOUNT_PATH'], db_name)
            self.db_name = db_path
        else:
            self.db_name = db_name
        
        self.lock = threading.Lock()
        self.init_database()

    def get_connection(self):
        """Create and return a database connection"""
        conn = sqlite3.connect(self.db_name, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def init_database(self):
        """Initialize database tables with all required columns"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            # Users table - with ALL required columns including is_admin
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    chat_id INTEGER PRIMARY KEY,
                    username TEXT,
                    first_name TEXT,
                    last_name TEXT,
                    plan TEXT DEFAULT 'free',
                    bomb_count INTEGER DEFAULT 0,
                    total_bomb_time INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_bomb_time TIMESTAMP,
                    plan_expiry TIMESTAMP,
                    is_banned INTEGER DEFAULT 0,
                    is_admin INTEGER DEFAULT 0,
                    total_spam INTEGER DEFAULT 0,
                    total_requests_sent INTEGER DEFAULT 0,
                    total_successful INTEGER DEFAULT 0
                )
            ''')
            
            # Check if is_admin column exists, if not add it
            cursor.execute("PRAGMA table_info(users)")
            columns = [column[1] for column in cursor.fetchall()]
            
            if 'is_admin' not in columns:
                cursor.execute('ALTER TABLE users ADD COLUMN is_admin INTEGER DEFAULT 0')
                print("✅ Added is_admin column to users table")
            
            if 'total_spam' not in columns:
                cursor.execute('ALTER TABLE users ADD COLUMN total_spam INTEGER DEFAULT 0')
            
            if 'total_requests_sent' not in columns:
                cursor.execute('ALTER TABLE users ADD COLUMN total_requests_sent INTEGER DEFAULT 0')
            
            if 'total_successful' not in columns:
                cursor.execute('ALTER TABLE users ADD COLUMN total_successful INTEGER DEFAULT 0')
            
            # Bombing sessions table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS bombing_sessions (
                    session_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER,
                    target_number TEXT,
                    start_time TIMESTAMP,
                    end_time TIMESTAMP,
                    duration INTEGER,
                    requests_sent INTEGER DEFAULT 0,
                    successful_requests INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'active',
                    plan_used TEXT,
                    speed_used INTEGER,
                    FOREIGN KEY (chat_id) REFERENCES users (chat_id)
                )
            ''')
            
            # Admin actions log
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS admin_logs (
                    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    admin_id INTEGER,
                    action TEXT,
                    target_user INTEGER,
                    details TEXT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            
            # Payments/upgrades table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS payments (
                    payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER,
                    plan TEXT,
                    amount REAL,
                    payment_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    expiry_date TIMESTAMP,
                    status TEXT DEFAULT 'completed',
                    FOREIGN KEY (chat_id) REFERENCES users (chat_id)
                )
            ''')
            
            # API statistics table (ADMIN ONLY - HIDDEN FROM USERS)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS api_stats (
                    api_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    api_name TEXT,
                    api_type TEXT,
                    total_attempts INTEGER DEFAULT 0,
                    total_success INTEGER DEFAULT 0,
                    last_used TIMESTAMP,
                    is_active INTEGER DEFAULT 1
                )
            ''')
            
            # Check if api_stats table has all columns
            cursor.execute("PRAGMA table_info(api_stats)")
            api_columns = [column[1] for column in cursor.fetchall()]
            
            if 'api_type' not in api_columns:
                cursor.execute('ALTER TABLE api_stats ADD COLUMN api_type TEXT DEFAULT "unknown"')
                print("✅ Added api_type column to api_stats table")
            
            # Plan durations table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS plan_durations (
                    duration_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_name TEXT,
                    duration_days INTEGER,
                    price INTEGER
                )
            ''')
            
            # Insert default plan durations if not exists
            cursor.execute('SELECT COUNT(*) FROM plan_durations')
            if cursor.fetchone()[0] == 0:
                # Premium plan durations
                premium_durations = [
                    ('premium', 1, 29),
                    ('premium', 30, 139),
                    ('premium', 90, 319),
                    ('premium', 180, 519),
                    ('premium', 365, 1029)
                ]
                
                # Ultra plan durations
                ultra_durations = [
                    ('ultra', 30, 239),
                    ('ultra', 90, 319),
                    ('ultra', 180, 519),
                    ('ultra', 365, 1029)
                ]
                
                cursor.executemany('INSERT INTO plan_durations (plan_name, duration_days, price) VALUES (?, ?, ?)', 
                                  premium_durations + ultra_durations)
            
            conn.commit()
            conn.close()

    def add_user(self, chat_id: int, username: str, first_name: str, last_name: str = ""):
        """Add a new user to the database - FREE PLANS NEVER EXPIRE"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            # Check if user already exists
            cursor.execute('SELECT * FROM users WHERE chat_id = ?', (chat_id,))
            existing_user = cursor.fetchone()
            
            if existing_user:
                # User exists, update username/name
                cursor.execute('''
                    UPDATE users 
                    SET username = ?, first_name = ?, last_name = ?
                    WHERE chat_id = ?
                ''', (username, first_name, last_name, chat_id))
            else:
                # New user - FREE PLAN NEVER EXPIRES (set expiry far in future)
                expiry_date = datetime.now() + timedelta(days=36500)  # 100 years
                cursor.execute('''
                    INSERT INTO users 
                    (chat_id, username, first_name, last_name, plan, plan_expiry, is_admin, is_banned)
                    VALUES (?, ?, ?, ?, 'free', ?, 0, 0)
                ''', (chat_id, username, first_name, last_name, expiry_date.strftime('%Y-%m-%d %H:%M:%S')))
            
            conn.commit()
            conn.close()

    def get_user(self, chat_id: int) -> Optional[Dict]:
        """Get user information"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            cursor.execute('SELECT * FROM users WHERE chat_id = ?', (chat_id,))
            row = cursor.fetchone()
            conn.close()
            
            return dict(row) if row else None

    def get_all_users(self) -> List[Dict]:
        """Get all users"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM users ORDER BY created_at DESC')
            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]

    def get_users_count(self) -> Dict:
        """Get user statistics counts"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            # Total users
            cursor.execute('SELECT COUNT(*) as count FROM users')
            total = cursor.fetchone()['count']
            
            # Users by plan
            cursor.execute('SELECT plan, COUNT(*) as count FROM users GROUP BY plan')
            plan_rows = cursor.fetchall()
            plans = {row['plan']: row['count'] for row in plan_rows}
            
            # Banned users
            cursor.execute('SELECT COUNT(*) as count FROM users WHERE is_banned = 1')
            banned = cursor.fetchone()['count']
            
            # Admin users
            cursor.execute('SELECT COUNT(*) as count FROM users WHERE is_admin = 1')
            admins = cursor.fetchone()['count']
            
            conn.close()
            
            return {
                'total': total,
                'free': plans.get('free', 0),
                'premium': plans.get('premium', 0),
                'ultra': plans.get('ultra', 0),
                'banned': banned,
                'admins': admins
            }

    def get_total_requests_stats(self) -> Dict:
        """Get total requests statistics"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            cursor.execute('SELECT SUM(total_requests_sent) as total, SUM(total_successful) as success FROM users')
            row = cursor.fetchone()
            
            conn.close()
            
            return {
                'total': row['total'] or 0,
                'success': row['success'] or 0
            }

    def get_recent_users(self, limit: int = 10) -> List[Dict]:
        """Get recent users"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM users ORDER BY created_at DESC LIMIT ?', (limit,))
            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]

    def get_recent_sessions(self, limit: int = 10) -> List[Dict]:
        """Get recent bombing sessions"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('''
                SELECT s.*, u.username, u.first_name 
                FROM bombing_sessions s
                JOIN users u ON s.chat_id = u.chat_id
                ORDER BY s.start_time DESC LIMIT ?
            ''', (limit,))
            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]

    def set_admin(self, chat_id: int, is_admin: int = 1):
        """Set or remove admin status"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            # First check if user exists
            cursor.execute('SELECT * FROM users WHERE chat_id = ?', (chat_id,))
            user = cursor.fetchone()
            
            if user:
                cursor.execute('UPDATE users SET is_admin = ? WHERE chat_id = ?', (is_admin, chat_id))
            else:
                # Create user with admin status
                expiry_date = datetime.now() + timedelta(days=36500)
                cursor.execute('''
                    INSERT INTO users (chat_id, username, first_name, last_name, plan, plan_expiry, is_admin, is_banned)
                    VALUES (?, ?, ?, ?, 'free', ?, ?, 0)
                ''', (chat_id, f"admin_{chat_id}", "Admin", "", expiry_date.strftime('%Y-%m-%d %H:%M:%S'), is_admin))
            
            conn.commit()
            conn.close()

    def is_admin(self, chat_id: int) -> bool:
        """Check if user is admin"""
        user = self.get_user(chat_id)
        return user and user.get('is_admin', 0) == 1

    def update_user_plan(self, chat_id: int, plan: str):
        """Update user's plan - FREE PLANS NEVER EXPIRE"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            if plan == 'free':
                # FREE PLAN NEVER EXPIRES
                expiry = datetime.now() + timedelta(days=36500)  # 100 years
            else:
                # Paid plans get 30-day expiry
                expiry = datetime.now() + timedelta(days=30)
            
            cursor.execute('''
                UPDATE users 
                SET plan = ?, plan_expiry = ?
                WHERE chat_id = ?
            ''', (plan, expiry.strftime('%Y-%m-%d %H:%M:%S'), chat_id))
            
            # Log payment/upgrade
            cursor.execute('''
                INSERT INTO payments (chat_id, plan, amount, expiry_date)
                VALUES (?, ?, ?, ?)
            ''', (chat_id, plan, 0.0, expiry.strftime('%Y-%m-%d %H:%M:%S')))
            
            conn.commit()
            conn.close()

    def update_user_plan_duration(self, chat_id: int, plan: str, days: int):
        """Update user's plan with custom duration"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            # Get price for this plan duration
            cursor.execute('SELECT price FROM plan_durations WHERE plan_name = ? AND duration_days = ?', (plan, days))
            price_row = cursor.fetchone()
            price = price_row['price'] if price_row else 0
            
            # Set expiry based on plan type
            if plan == 'free':
                # FREE PLAN NEVER EXPIRES
                expiry = datetime.now() + timedelta(days=36500)  # 100 years
            else:
                # Paid plans get specified days
                expiry = datetime.now() + timedelta(days=days)
            
            cursor.execute('''
                UPDATE users 
                SET plan = ?, plan_expiry = ?
                WHERE chat_id = ?
            ''', (plan, expiry.strftime('%Y-%m-%d %H:%M:%S'), chat_id))
            
            # Log payment/upgrade with actual price
            cursor.execute('''
                INSERT INTO payments (chat_id, plan, amount, expiry_date)
                VALUES (?, ?, ?, ?)
            ''', (chat_id, plan, price, expiry.strftime('%Y-%m-%d %H:%M:%S')))
            
            conn.commit()
            conn.close()
            return price

    def ban_user(self, chat_id: int):
        """Ban a user"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('UPDATE users SET is_banned = 1 WHERE chat_id = ?', (chat_id,))
            conn.commit()
            conn.close()

    def unban_user(self, chat_id: int):
        """Unban a user"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('UPDATE users SET is_banned = 0 WHERE chat_id = ?', (chat_id,))
            conn.commit()
            conn.close()

    def get_bombing_duration(self, plan: str) -> int:
        """Get bombing duration in seconds based on plan"""
        durations = {
            "free": 5 * 60,  # 5 minutes for free users
            "premium": 4 * 60 * 60,  # 4 hours
            "ultra": 24 * 60 * 60  # 24 hours
        }
        return durations.get(plan, 5 * 60)

    def can_user_bomb(self, chat_id: int) -> Tuple[bool, str]:
        """Check if user can bomb - FREE PLANS NEVER EXPIRE"""
        user = self.get_user(chat_id)
        if not user:
            return False, "User not found. Please /start first."
        
        if user.get('is_banned'):
            return False, "You are banned from using this bot."
        
        # Check plan expiry (only for paid plans)
        plan = user.get('plan', 'free')
        if plan != 'free':  # Only check expiry for paid plans
            expiry_str = user.get('plan_expiry')
            if expiry_str:
                try:
                    expiry_date = datetime.strptime(expiry_str, '%Y-%m-%d %H:%M:%S')
                    if datetime.now() > expiry_date:
                        # Auto-downgrade to free if expired (FREE NEVER EXPIRES)
                        self.update_user_plan(chat_id, 'free')
                        return True, "Plan expired, downgraded to free"
                except:
                    pass
        
        return True, "OK"

    def create_bombing_session(self, chat_id: int, target_number: str, plan: str, speed: int) -> int:
        """Create a new bombing session and return session ID"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            duration = self.get_bombing_duration(plan)
            start_time = datetime.now()
            end_time = start_time + timedelta(seconds=duration)
            
            cursor.execute('''
                INSERT INTO bombing_sessions 
                (chat_id, target_number, start_time, end_time, duration, plan_used, speed_used)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (chat_id, target_number, 
                  start_time.strftime('%Y-%m-%d %H:%M:%S'),
                  end_time.strftime('%Y-%m-%d %H:%M:%S'),
                  duration, plan, speed))
            
            session_id = cursor.lastrowid
            
            # Update user stats
            cursor.execute('''
                UPDATE users 
                SET bomb_count = bomb_count + 1,
                    last_bomb_time = ?
                WHERE chat_id = ?
            ''', (start_time.strftime('%Y-%m-%d %H:%M:%S'), chat_id))
            
            conn.commit()
            conn.close()
            
            return session_id

    def update_bombing_stats(self, session_id: int, requests_sent: int, successful: int):
        """Update bombing session statistics"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            # Get chat_id from session
            cursor.execute('SELECT chat_id FROM bombing_sessions WHERE session_id = ?', (session_id,))
            session = cursor.fetchone()
            
            if session:
                chat_id = session['chat_id']
                
                # Update session stats
                cursor.execute('''
                    UPDATE bombing_sessions 
                    SET requests_sent = requests_sent + ?,
                        successful_requests = successful_requests + ?
                    WHERE session_id = ?
                ''', (requests_sent, successful, session_id))
                
                # Update user total spam stats
                cursor.execute('''
                    UPDATE users 
                    SET total_spam = total_spam + ?,
                        total_requests_sent = total_requests_sent + ?,
                        total_successful = total_successful + ?
                    WHERE chat_id = ?
                ''', (requests_sent, requests_sent, successful, chat_id))
            
            conn.commit()
            conn.close()

    def end_bombing_session(self, session_id: int):
        """Mark bombing session as completed"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            cursor.execute('''
                UPDATE bombing_sessions 
                SET status = 'completed'
                WHERE session_id = ?
            ''', (session_id,))
            
            conn.commit()
            conn.close()

    def get_active_session_count(self, chat_id: int) -> int:
        """Get number of active bombing sessions for a user"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('''
                SELECT COUNT(*) as count FROM bombing_sessions 
                WHERE chat_id = ? AND status = 'active'
            ''', (chat_id,))
            row = cursor.fetchone()
            conn.close()
            return row['count'] if row else 0

    def get_total_active_sessions(self) -> int:
        """Get total active bombing sessions"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) as count FROM bombing_sessions WHERE status = "active"')
            row = cursor.fetchone()
            conn.close()
            return row['count'] if row else 0

    def get_protected_numbers_count(self) -> int:
        """Get count of protected numbers (stored in bot.py global)"""
        # This is handled in bot.py
        return 0

    def log_admin_action(self, admin_id: int, action: str, target_user: int = None, details: str = ""):
        """Log admin actions"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO admin_logs (admin_id, action, target_user, details)
                VALUES (?, ?, ?, ?)
            ''', (admin_id, action, target_user, details))
            conn.commit()
            conn.close()

    def get_admin_logs(self, limit: int = 20) -> List[Dict]:
        """Get recent admin logs"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('''
                SELECT l.*, u.username as admin_username
                FROM admin_logs l
                LEFT JOIN users u ON l.admin_id = u.chat_id
                ORDER BY l.timestamp DESC LIMIT ?
            ''', (limit,))
            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]

    def update_api_stats(self, api_name: str, api_type: str, success: bool):
        """Update API statistics (ADMIN ONLY - HIDDEN FROM USERS)"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            cursor.execute('SELECT * FROM api_stats WHERE api_name = ?', (api_name,))
            existing = cursor.fetchone()
            
            if existing:
                cursor.execute('''
                    UPDATE api_stats 
                    SET total_attempts = total_attempts + 1,
                        total_success = total_success + ?,
                        last_used = CURRENT_TIMESTAMP
                    WHERE api_name = ?
                ''', (1 if success else 0, api_name))
            else:
                cursor.execute('''
                    INSERT INTO api_stats (api_name, api_type, total_attempts, total_success, last_used)
                    VALUES (?, ?, 1, ?, CURRENT_TIMESTAMP)
                ''', (api_name, api_type, 1 if success else 0))
            
            conn.commit()
            conn.close()

    def get_api_stats(self, limit: int = 20) -> List[Dict]:
        """Get API statistics"""
        with self.lock:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('''
                SELECT * FROM api_stats 
                ORDER BY total_attempts DESC LIMIT ?
            ''', (limit,))
            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]

    def format_plan_expiry(self, expiry_str: str) -> str:
        """Format plan expiry date - Free plans never expire"""
        try:
            expiry_date = datetime.strptime(expiry_str, '%Y-%m-%d %H:%M:%S')
            now = datetime.now()
            if expiry_date < now:
                return "EXPIRED"
            
            delta = expiry_date - now
            days = delta.days
            hours = delta.seconds // 3600
            
            if days > 0:
                return f"{days} days"
            else:
                return f"{hours} hours"
        except:
            return "Never expires"

    def format_joined_date(self, joined_str: str) -> str:
        """Format joined date"""
        try:
            joined_date = datetime.strptime(joined_str, '%Y-%m-%d %H:%M:%S')
            return joined_date.strftime("%d %b %Y")
        except:
            return "Unknown"


# Create global database instance
db = Database()