from flask import Flask, render_template, request, redirect, url_for, flash
import sqlite3
import random
from datetime import datetime
 

app = Flask(__name__)
app.secret_key = "college_management_secret" 

# Helper function to create a database connection
def get_db_connection():
    conn = sqlite3.connect('fee_management.db')
    conn.row_factory = sqlite3.Row # Allows accessing columns by name
    return conn

# Database initialization and indexing for performance
def init_db():
    conn = get_db_connection()
    # Table to store student personal details
    conn.execute('''CREATE TABLE IF NOT EXISTS Students (
                    prn_no TEXT PRIMARY KEY, 
                    name TEXT, 
                    student_class TEXT, 
                    roll_no INTEGER, 
                    mobile_no TEXT)''')
    
    # Table to store transaction records
    conn.execute('''CREATE TABLE IF NOT EXISTS Payments (
                    receipt_no TEXT PRIMARY KEY, 
                    prn_no TEXT, 
                    amount_paid REAL, 
                    payment_date TEXT, 
                    pay_mode TEXT, 
                    fee_head TEXT, 
                    utr_no TEXT)''')
    
    # Create index on PRN to speed up search queries for 1000+ records
    conn.execute('CREATE INDEX IF NOT EXISTS idx_prn_payments ON Payments(prn_no)')
    conn.commit()
    conn.close()

init_db()

# Dashboard: Handles student listing, search, and pagination
@app.route('/')
@app.route('/page/<int:page>')
def index(page=1):
    per_page = 20  # Limit records per page
    offset = (page - 1) * per_page
    search_query = request.args.get('search', '')

    conn = get_db_connection()
    
    # Core SQL query to fetch student data and calculate pending balance
    base_sql = '''
        SELECT s.*, 
        COALESCE(SUM(CASE WHEN p.fee_head = 'COLLEGE FEES' THEN p.amount_paid ELSE 0 END), 0) as total_paid,
        (20000 - COALESCE(SUM(CASE WHEN p.fee_head = 'COLLEGE FEES' THEN p.amount_paid ELSE 0 END), 0)) as balance
        FROM Students s 
        LEFT JOIN Payments p ON s.prn_no = p.prn_no
    '''
    
    # Apply search filter if search_query is provided
    if search_query:
        students = conn.execute(base_sql + ' WHERE s.prn_no LIKE ? OR s.name LIKE ? GROUP BY s.prn_no LIMIT ? OFFSET ?', 
                                ('%'+search_query+'%', '%'+search_query+'%', per_page, offset)).fetchall()
    else:
        students = conn.execute(base_sql + ' GROUP BY s.prn_no LIMIT ? OFFSET ?', (per_page, offset)).fetchall()
        
    conn.close()
    return render_template('index.html', students=students, page=page, search=search_query)

# Route to register a new student
@app.route('/add_student', methods=['POST'])
def add_student():
    conn = get_db_connection()
    try:
        conn.execute('INSERT INTO Students VALUES (?,?,?,?,?)', 
                     (request.form['prn'], request.form['name'], request.form['student_class'], request.form['roll'], request.form['mobile']))
        conn.commit()
    except:
        pass # Handle duplicate PRN or invalid input silently
    finally:
        conn.close()
    return redirect(url_for('index'))

# Route to process fee payments with limit validation
@app.route('/record_payment', methods=['POST'])
def record_payment():
    prn = request.form['prn_no']
    amt = float(request.form['amount'])
    head = request.form['fee_head']
    
    # Defined limits for different fee categories
    LIMITS = {'COLLEGE FEES': 20000, 'EXAM FEES': 1500, 'CONVOCATION FEES': 500}
    
    conn = get_db_connection()
    if head in LIMITS:
        # Check current total paid amount for the specific fee head
        check = conn.execute('SELECT SUM(amount_paid) as total FROM Payments WHERE prn_no = ? AND fee_head = ?', (prn, head)).fetchone()
        paid = check['total'] if check['total'] else 0
        
        # Validation: Ensure new payment does not exceed the allowed limit
        if (paid + amt) > LIMITS[head]:
            conn.close()
            return f"<script>alert('Limit Exceeded! {head} limit is {LIMITS[head]}'); window.location.href='/';</script>"

    # Generate a unique 10-digit receipt number
    receipt = str(random.randint(1000000000, 9999999999))
    conn.execute('INSERT INTO Payments VALUES (?,?,?,?,?,?,?)', 
                 (receipt, prn, amt, request.form['date'], request.form['pay_mode'], head, request.form.get('utr_no', '-')))
    conn.commit()
    conn.close()
    return redirect(url_for('view_receipt', receipt_no=receipt))

# Route to cancel/delete a payment entry
@app.route('/delete_payment/<receipt_no>')
def delete_payment(receipt_no):
    conn = get_db_connection()
    payment = conn.execute('SELECT prn_no FROM Payments WHERE receipt_no = ?', (receipt_no,)).fetchone()
    if payment:
        prn = payment['prn_no']
        conn.execute('DELETE FROM Payments WHERE receipt_no = ?', (receipt_no,))
        conn.commit()
        conn.close()
        # Returns user back to the specific student's history page
        return f"<script>alert('Payment Deleted!'); window.location.href='/history/{prn}';</script>"
    conn.close()
    return redirect(url_for('index'))

# Route to generate and display the receipt
@app.route('/receipt/<receipt_no>')
def view_receipt(receipt_no):
    conn = get_db_connection()
    r = conn.execute('SELECT p.*, s.name, s.student_class FROM Payments p JOIN Students s ON p.prn_no = s.prn_no WHERE p.receipt_no = ?', (receipt_no,)).fetchone()
    
    # Calculate latest pending balance for display on the receipt
    check = conn.execute("SELECT SUM(amount_paid) as total FROM Payments WHERE prn_no = ? AND fee_head = 'COLLEGE FEES'", (r['prn_no'],)).fetchone()
    rem_bal = max(0, 20000 - (check['total'] if check['total'] else 0))
    conn.close()
    
    # Convert amount digits to English words
    words = num2words(int(r['amount_paid']), lang='en_IN').title()
    # Format date string for printing
    p_date = datetime.strptime(r['payment_date'], '%Y-%m-%d').strftime('%d-%m-%Y')
    
    return render_template('receipt.html', data=r, print_date=p_date, amount_in_words=words, balance=int(rem_bal))

# Route to view full payment history of a student
@app.route('/history/<prn>')
def history(prn):
    conn = get_db_connection()
    s = conn.execute('SELECT * FROM Students WHERE prn_no = ?', (prn,)).fetchone()
    p = conn.execute('SELECT * FROM Payments WHERE prn_no = ? ORDER BY payment_date DESC', (prn,)).fetchall()
    
    # Calculate pending balance for the history header
    check = conn.execute("SELECT SUM(amount_paid) as total FROM Payments WHERE prn_no = ? AND fee_head = 'COLLEGE FEES'", (prn,)).fetchone()
    rem_bal = max(0, 20000 - (check['total'] if check['total'] else 0))
    conn.close()
    return render_template('history.html', student=s, payments=p, balance=int(rem_bal))

if __name__ == '__main__':
    # Local production server
    app.run(debug=True)