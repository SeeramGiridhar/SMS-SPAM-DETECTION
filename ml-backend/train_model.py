import sys
from pathlib import Path
import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

SAMPLE_DATA = [
    ("Rs. 450.00 debited from A/c [ACCT] via UPI to Zomato", "safe"),
    ("INR 12000.00 credited to your A/c [ACCT] on 15-Dec", "safe"),
    ("Your OTP is [OTP] for login. Do not share with anyone.", "safe"),
    ("Hey, are we meeting at college tomorrow at 10?", "safe"),
    ("UPI payment of Rs 199.00 to Jio Prepaid successful.", "safe"),
    ("Your Amazon order has been shipped and will arrive tomorrow.", "safe"),
    ("Dear customer, your debit card has been blocked as requested. Contact bank branch.", "safe"),
    ("Reminder: Semester fee payment deadline is Friday.", "safe"),
    ("Rs 2500 withdrawn from ATM. Avl Bal Rs 8450.", "safe"),
    ("Your train ticket PNR is confirmed for Coach S4.", "safe"),
    ("Swiggy refund of Rs 320.00 has been credited to your account.", "safe"),
    ("Can you send me the notes for DBMS lecture?", "safe"),
    ("Congratulations! You won Rs 50,000 cash prize. Click http://bit.ly/winnow to claim now!", "spam"),
    ("URGENT: Your bank KYC is suspended. Verify your account immediately at http://tinyurl.com/kyc", "spam"),
    ("Instant loan approved up to 5 Lakhs! Zero documents. Click here to claim.", "spam"),
    ("You are selected as lucky winner for free gift voucher. Claim now!", "spam"),
    ("Account blocked! Update PAN/KYC today via this link to avoid freeze.", "spam"),
    ("Win jackpot Rs 10 Lakh daily! Register free at http://bit.ly/jackpot99", "spam"),
    ("Claim your free iPhone 15 reward now before it expires! Click http://tinyurl.com/free15", "spam"),
    ("Dear user, your electricity will be disconnected tonight. Call immediately or update KYC.", "spam"),
    ("Work from home and earn Rs 5000 per day! Join Telegram now.", "spam"),
    ("Pre-approved personal loan of 3 Lakh with 0% interest. Click here to apply.", "spam"),
    ("Exclusive lottery winner! Send Rs 500 processing fee to claim prize.", "spam"),
    ("Alert: Your UPI wallet is suspended. Verify OTP at http://bit.ly/upi-verify", "spam"),
]


def train(csv_path: str | None = None, out_path: str = "spam_model.joblib") -> None:
    if csv_path and Path(csv_path).exists():
        df = pd.read_csv(csv_path)
        if "category" in df.columns and "text" in df.columns:
            df = df.dropna(subset=["text", "category"])
            texts = df["text"].astype(str).tolist()
            labels = ["spam" if str(c).upper() == "SPAM" else "safe" for c in df["category"]]
        else:
            raise ValueError("CSV must contain 'text' and 'category' columns")
    else:
        texts = [t for t, _ in SAMPLE_DATA]
        labels = [l for _, l in SAMPLE_DATA]

    pipeline = Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), lowercase=True)),
        ("clf", LogisticRegression(max_iter=500)),
    ])
    pipeline.fit(texts, labels)
    joblib.dump(pipeline, out_path)
    print(f"Saved model to {out_path} (trained on {len(texts)} samples)")


if __name__ == "__main__":
    csv_arg = sys.argv[1] if len(sys.argv) > 1 else None
    train(csv_arg)
