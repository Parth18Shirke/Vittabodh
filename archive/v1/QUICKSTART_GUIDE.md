# 🚀 VittaBodha — Complete Setup & Running Guide

**Your loan intelligence platform is ready! Follow these simple steps to get it running.**

---

## 📦 What You Have

A production-ready full-stack application with:
- ✅ Flask backend with TensorFlow deep learning model
- ✅ Firebase authentication (email + Google OAuth)
- ✅ ELRS (Explainable Loan Risk Scoring) system
- ✅ Gemini AI explanation generation
- ✅ Beautiful responsive frontend with your logo
- ✅ Docker containerization
- ✅ Complete documentation

---

## ⚡ Quick Start (5 Minutes)

### **For Windows:**

1. **Download & Extract**
   - Extract `vittabodha.zip` to `C:\Users\YourName\Documents\`

2. **Open Command Prompt**
   - Press `Win + R`
   - Type `cmd`
   - Press Enter

3. **Navigate to Project**
   ```bash
   cd Documents\vittabodha
   ```

4. **Run Auto-Setup**
   ```bash
   quickstart.bat
   ```

5. **Start Application**
   ```bash
   python app.py
   ```

6. **Open Browser**
   ```
   http://localhost:5000
   ```

### **For macOS/Linux:**

1. **Extract Project**
   ```bash
   unzip vittabodha.zip
   cd vittabodha
   ```

2. **Run Auto-Setup**
   ```bash
   chmod +x quickstart.sh
   ./quickstart.sh
   ```

3. **Start Application**
   ```bash
   python3 app.py
   ```

4. **Open Browser**
   ```
   http://localhost:5000
   ```

---

## 📋 Manual Setup (If Auto-Setup Doesn't Work)

### **Step 1: Install Python**
- Windows: https://www.python.org/downloads/
- macOS: `brew install python3`
- Linux: `sudo apt install python3 python3-pip`

### **Step 2: Create Virtual Environment**

**Windows:**
```bash
python -m venv venv
venv\Scripts\activate
```

**macOS/Linux:**
```bash
python3 -m venv venv
source venv/bin/activate
```

### **Step 3: Install Dependencies**
```bash
pip install -r requirements.txt
```

### **Step 4: Start Application**
```bash
python app.py
```

### **Step 5: Access**
Open browser → **http://localhost:5000**

---

## 🎯 First Time Using the App

### **1. Sign Up**
- Click "Sign Up" tab
- Enter any email and password (e.g., `test@example.com` / `test123456`)
- Click "Create Account"
- Or click "Continue with Google"

### **2. Fill Loan Form**
- Complete all 25 fields across 6 sections
- Use the test data below for quick testing

### **3. Submit & Get Results**
- Click "🔍 Analyse Application"
- Wait 3-5 seconds for results
- See:
  - ✅/❌ Approval decision
  - 📊 ELRS score with 5 pillars
  - ✨ AI-generated explanation

### **4. Try Different Scenarios**
- Test with strong applicant → Should get Approved
- Test with weak applicant → Should get Rejected

---

## 🧪 Test Data (Copy & Paste)

### **Strong Applicant (Should Approve):**
```
Age: 35
Gender: Male
Marital Status: Married
Education: Bachelor
Nationality: India
Region: Urban
Employment Type: Salaried
Industry Sector: IT
Years of Experience: 10
Monthly Income: 100000
Monthly Expenses: 30000
Savings Balance: 500000
Investment Value: 200000
Existing EMI: 8000
Credit Score: 800
Past Defaults: 0
Late Payments: 0
Existing Loans: 1
Current Job Duration: 36
Dependents: 2
Loan Amount: 500000
Loan Purpose: Home
Loan Tenure: 20
Collateral Value: 600000
Guarantor Available: Yes
```

### **Weak Applicant (Should Reject):**
```
Age: 25
Gender: Female
Marital Status: Single
Education: High School
Nationality: India
Region: Rural
Employment Type: Contract
Industry Sector: Retail
Years of Experience: 1
Monthly Income: 25000
Monthly Expenses: 20000
Savings Balance: 50000
Investment Value: 0
Existing EMI: 5000
Credit Score: 450
Past Defaults: 2
Late Payments: 5
Existing Loans: 3
Current Job Duration: 6
Dependents: 2
Loan Amount: 500000
Loan Purpose: Personal
Loan Tenure: 5
Collateral Value: 100000
Guarantor Available: No
```

---

## 🌍 Using Different Port

If port 5000 is occupied, edit `app.py` last line:

```python
if __name__ == "__main__":
    app.run(debug=True, port=8000)  # Change 5000 to 8000
```

Then access: **http://localhost:8000**

---

## 📁 File Structure

```
vittabodha/
├── app.py                         ← Backend Flask application
├── requirements.txt               ← Python dependencies
├── .env                          ← API keys (already configured)
├── README.md                     ← Detailed documentation
├── RUNNING.md                    ← Step-by-step guide
├── DEPLOYMENT.md                 ← Production deployment
├── IMPLEMENTATION_SUMMARY.md     ← Project overview
├── Dockerfile                    ← Docker setup
├── docker-compose.yml            ← Docker compose
├── quickstart.sh                 ← macOS/Linux setup script
├── quickstart.bat                ← Windows setup script
├── .gitignore                    ← Git ignore file
├── templates/
│   └── index.html               ← Frontend (HTML + JS)
├── static/
│   └── logo.jpeg                ← Your VittaBodha logo
├── loan_approval_dl_model.keras ← TensorFlow model
├── label_encoders.pkl           ← Categorical encoders
└── scaler.pkl                   ← Feature scaler
```

---

## 🐳 Using Docker (Optional)

If you have Docker installed:

```bash
# Build image
docker build -t vittabodha:latest .

# Run container
docker run -d -p 5000:5000 \
  -e GEMINI_API_KEY="REMOVED" \
  --name vittabodha \
  vittabodha:latest

# Check status
docker ps

# View logs
docker logs -f vittabodha

# Stop
docker stop vittabodha
```

Access: **http://localhost:5000**

---

## 🔧 Troubleshooting

### **"Python not found"**
- **Windows:** Make sure you checked "Add Python to PATH" during installation
- **macOS/Linux:** Use `python3` instead of `python`

### **"No module named 'flask'"**
```bash
# Activate virtual environment, then:
pip install -r requirements.txt
```

### **"tensorflow not found"**
```bash
# Install all dependencies
pip install -r requirements.txt --no-cache-dir
# This may take 5+ minutes on first run
```

### **"Port 5000 already in use"**

**Windows:**
```bash
netstat -ano | findstr :5000
taskkill /PID <PID> /F
```

**macOS/Linux:**
```bash
lsof -i :5000
kill -9 <PID>
```

### **Firebase login not working**
- Check browser console (Press F12)
- Make sure internet connection is active
- Firebase config is pre-configured in the app

### **Slow loading**
- TensorFlow takes 5-10 seconds on first load
- Subsequent requests are much faster

---

## 🌐 Deploying to Production

### **Quick Deploy to Heroku:**
```bash
# Install Heroku CLI, then:
heroku create your-app-name
heroku config:set GEMINI_API_KEY="your_key"
git push heroku main
```

### **Deploy to Railway (Easiest):**
1. Go to https://railway.app
2. Connect your GitHub repo
3. Add environment variables
4. Auto-deploy on push

See **DEPLOYMENT.md** for detailed instructions.

---

## 📊 Understanding ELRS Scores

**ELRS = Explainable Loan Risk Score (0-100)**

- **70-100:** Low Risk 🟢 (Likely to Approve)
- **45-69:** Moderate Risk 🟡 (Depends on other factors)
- **0-44:** High Risk 🔴 (Likely to Reject)

**5 Pillars Breakdown:**

1. **Credit Health (0-25):** Credit score, defaults, late payments
2. **Income & Stability (0-25):** Income, experience, job tenure
3. **Asset & Collateral (0-20):** Savings, investments, collateral
4. **Debt Burden (0-15):** Existing loans, EMI ratio
5. **Profile Risk (0-15):** Education, employment, age

---

## 🔑 API Keys (Pre-Configured)

✅ **Gemini API Key:** Already set in `.env`  
✅ **Firebase Config:** Already set in `index.html`  
✅ **Ready to use!** No additional setup needed

---

## 📚 More Information

- **Full README:** See `README.md`
- **Step-by-step Guide:** See `RUNNING.md`
- **Production Deployment:** See `DEPLOYMENT.md`
- **Project Details:** See `IMPLEMENTATION_SUMMARY.md`

---

## ✨ Features at a Glance

✅ Deep learning model for approval prediction  
✅ ELRS scoring with 5 risk pillars  
✅ Gemini AI explanation generation  
✅ Firebase authentication  
✅ Beautiful responsive UI  
✅ 25-field comprehensive form  
✅ Real-time validation  
✅ Production-ready Docker setup  
✅ Complete documentation  
✅ Your custom VittaBodha logo  

---

## 🎉 You're All Set!

Your VittaBodha application is complete and ready to use.

**Next Steps:**
1. ✅ Extract the project
2. ✅ Run quickstart script (or manual setup)
3. ✅ Start the application
4. ✅ Open http://localhost:5000
5. ✅ Sign up and test
6. ✅ (Optional) Deploy to production

**Happy lending! 🚀**

---

**Version:** 1.0.0  
**Last Updated:** June 2026  
**Status:** Production Ready ✅
