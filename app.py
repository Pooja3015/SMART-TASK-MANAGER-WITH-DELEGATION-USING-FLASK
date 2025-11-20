from flask import Flask, render_template, request, redirect, url_for, flash, session, send_from_directory, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_mail import Mail, Message
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from werkzeug.exceptions import RequestEntityTooLarge  # NEW
from datetime import datetime
import os

app = Flask(__name__)
app.secret_key = 'your_secret_key'

# File upload config
UPLOAD_FOLDER = os.path.join(os.path.abspath(os.path.dirname(__file__)), 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'pdf', 'txt', 'docx'}

# Set max upload size to 25 MB
app.config['MAX_CONTENT_LENGTH'] = 25 * 1024 * 1024  # 25 MB

# Database setup
basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'tasks.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Email config
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = 'poojagangadhar7000@gmail.com'
app.config['MAIL_PASSWORD'] = 'xtpb bsdl qomd wtsa'

mail = Mail(app)
db = SQLAlchemy(app)

# ========== NEW: File too large error handler ==========
@app.errorhandler(RequestEntityTooLarge)
def handle_large_file(e):
    flash('File size exceeds 25MB. Please upload a smaller file.')
    return redirect(request.url)
# =======================================================


# Models
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)


class Task(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    due_date = db.Column(db.DateTime, nullable=True)
    done = db.Column(db.Boolean, default=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    file_name = db.Column(db.String(200))
    priority = db.Column(db.Integer, default=2)
    delegate_email = db.Column(db.String(120))


with app.app_context():
    db.create_all()


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def parse_due_date_from_form():
    """Parse 12-hour format date and time from form inputs."""
    date_part = request.form.get('due_date_date')
    hour_part = request.form.get('due_date_hour')
    minute_part = request.form.get('due_date_minute')
    ampm = request.form.get('due_date_ampm')

    if date_part and hour_part and minute_part and ampm:
        hour = int(hour_part)
        minute = int(minute_part)
        if ampm == "PM" and hour != 12:
            hour += 12
        if ampm == "AM" and hour == 12:
            hour = 0
        return datetime.strptime(f"{date_part} {hour}:{minute}", "%Y-%m-%d %H:%M")
    return None


@app.route('/')
def home():
    if 'user_id' in session:
        if session.get('show_welcome'):
            return redirect(url_for('welcome'))
        return redirect(url_for('index'))
    return redirect(url_for('login'))


@app.route('/welcome')
def welcome():
    if 'user_id' in session:
        if not session.get('show_welcome', False):
            return redirect(url_for('index'))
        session['show_welcome'] = False
    return render_template('welcome.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = generate_password_hash(request.form['password'])
        if User.query.filter_by(username=username).first():
            flash('Username already exists.')
            return redirect(url_for('register'))
        db.session.add(User(username=username, password=password))
        db.session.commit()
        flash('Registered! Please log in.')
        return redirect(url_for('login'))
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form['username']).first()
        if user and check_password_hash(user.password, request.form['password']):
            session['user_id'] = user.id
            session['username'] = user.username
            session['show_welcome'] = True
            return redirect(url_for('welcome'))
        flash('Invalid login.')
    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out!')
    return redirect(url_for('login'))


@app.route('/tasks')
def index():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    tasks = Task.query.filter_by(user_id=session['user_id']).order_by(Task.due_date).all()
    total = len(tasks)
    completed = len([t for t in tasks if t.done])
    pending = total - completed
    current_time = datetime.now()
    return render_template('index.html', tasks=tasks, username=session['username'],
                           total=total, completed=completed, pending=pending, current_time=current_time)


@app.route('/add', methods=['POST'])
def add():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    task_name = request.form['task']
    description = request.form.get('description')
    priority = int(request.form.get('priority', 2))
    delegate_email = request.form.get('delegate_email')
    due_date = parse_due_date_from_form()

    file = request.files.get('file')
    file_name = None
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        file_name = filename

    new_task = Task(name=task_name, description=description, due_date=due_date,
                    user_id=session['user_id'], file_name=file_name, priority=priority,
                    delegate_email=delegate_email)
    db.session.add(new_task)
    db.session.commit()

    if delegate_email:
        try:
            msg = Message('Task Assigned to You',
                          sender=app.config['MAIL_USERNAME'],
                          recipients=[delegate_email])
            msg.body = f'''Hi,

You have been delegated a task:

Task: {task_name}
Description: {description or 'N/A'}
Due Date: {due_date.strftime('%Y-%m-%d %I:%M %p') if due_date else 'No due date'}
Priority: {priority}

Regards,
{session['username']}
'''
            mail.send(msg)
            flash('Task added and email sent.')
        except Exception:
            flash('Task added, but failed to send email.')
    else:
        flash('Task added.')

    return redirect(url_for('index'))


@app.route('/complete/<int:task_id>')
def complete(task_id):
    task = Task.query.get_or_404(task_id)
    if task.user_id != session['user_id']:
        return redirect(url_for('index'))
    task.done = True
    db.session.commit()
    flash('Task marked as complete.')
    return redirect(url_for('index'))


@app.route('/delete/<int:task_id>')
def delete(task_id):
    task = Task.query.get_or_404(task_id)
    if task.user_id != session['user_id']:
        return redirect(url_for('index'))

    if task.file_name:
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], task.file_name)
        if os.path.exists(file_path):
            os.remove(file_path)

    db.session.delete(task)
    db.session.commit()
    flash('Task deleted.')
    return redirect(url_for('index'))


@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


@app.route('/calendar')
def calendar():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return render_template('calendar.html')


@app.route('/edit/<int:task_id>', methods=['GET', 'POST'])
def edit(task_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    task = Task.query.get_or_404(task_id)
    if task.user_id != session['user_id']:
        flash("You don't have permission to edit this task.")
        return redirect(url_for('index'))

    if request.method == 'POST':
        task.name = request.form['task']
        task.description = request.form.get('description')
        task.priority = int(request.form.get('priority', 2))
        task.due_date = parse_due_date_from_form()
        task.delegate_email = request.form.get('delegate_email')

        db.session.commit()
        flash('Task updated successfully.')
        return redirect(url_for('index'))

    return render_template('edit_task.html', task=task)


@app.route('/events')
def events():
    if 'user_id' not in session:
        return jsonify([])
    tasks = Task.query.filter_by(user_id=session['user_id']).all()
    event_list = []
    for task in tasks:
        if task.due_date:
            event_list.append({
                'id': task.id,
                'title': task.name,
                'start': task.due_date.isoformat(),
                'color': '#28a745' if task.done else '#ffc107'
            })
    return jsonify(event_list)


if __name__ == '__main__':
    app.run(debug=True)
