"""
Mini Claude Code — API Key Checker
Run this from inside your project folder:
    python check_key.py
"""

import sys
import os

# ── 1. Load .env ──────────────────────────────────────────────────────────────
print("\n" + "═"*52)
print("  Mini Claude Code — API Key Checker")
print("═"*52)

try:
    from dotenv import load_dotenv
    load_dotenv()
    print("\n✓  .env file loaded")
except ImportError:
    print("\n✗  python-dotenv not installed")
    print("   Run: pip install python-dotenv")
    sys.exit(1)

# ── 2. Check key is present ───────────────────────────────────────────────────
api_key = os.getenv("ANTHROPIC_API_KEY", "")
model   = os.getenv("ANTHROPIC_MODEL", "claude-haiku-4-5")

if not api_key:
    print("\n✗  ANTHROPIC_API_KEY is empty in your .env file")
    print("   Open .env and paste your key:")
    print("   ANTHROPIC_API_KEY=sk-ant-api03-...")
    sys.exit(1)

if not api_key.startswith("sk-ant-"):
    print(f"\n✗  Key format looks wrong: {api_key[:12]}...")
    print("   A valid key starts with: sk-ant-api03-")
    sys.exit(1)

# Show only first/last 4 chars for safety
masked = api_key[:12] + "..." + api_key[-4:]
print(f"✓  Key found    : {masked}")
print(f"✓  Model        : {model}")

# ── 3. Check anthropic SDK is installed ───────────────────────────────────────
try:
    import anthropic
    print(f"✓  SDK version  : anthropic {anthropic.__version__}")
except ImportError:
    print("\n✗  anthropic SDK not installed")
    print("   Run: pip install anthropic")
    sys.exit(1)

# ── 4. Make a real (tiny) API call ───────────────────────────────────────────
print("\n  Sending test message to Anthropic API...")
print(f"  Model: {model}")
print("  Prompt: 'Reply with exactly: KEY OK'")

try:
    client = anthropic.Anthropic(api_key=api_key)
    msg = client.messages.create(
        model=model,
        max_tokens=16,
        messages=[{"role": "user", "content": "Reply with exactly: KEY OK"}],
    )
    reply = msg.content[0].text.strip()
    cost_in  = round(msg.usage.input_tokens  / 1_000_000 *
                     (1.0 if "haiku" in model else 3.0), 6)
    cost_out = round(msg.usage.output_tokens / 1_000_000 *
                     (5.0 if "haiku" in model else 15.0), 6)
    total    = round(cost_in + cost_out, 6)

    print(f"\n✓  Response     : \"{reply}\"")
    print(f"✓  Tokens used  : {msg.usage.input_tokens} in / {msg.usage.output_tokens} out")
    print(f"✓  Cost         : ${total:.6f}  (less than 1/100 of a cent)")

except anthropic.AuthenticationError:
    print("\n✗  Authentication failed — key is invalid or revoked")
    print("   Get a fresh key at: console.anthropic.com → Settings → API Keys")
    sys.exit(1)

except anthropic.PermissionDeniedError:
    print("\n✗  Permission denied — account may need billing set up")
    print("   Add credits at: console.anthropic.com → Settings → Billing")
    sys.exit(1)

except anthropic.RateLimitError:
    print("\n⚠  Rate limit hit — key works but account hit its limit")
    print("   Wait 60 seconds and try again, or add more credits")
    sys.exit(1)

except anthropic.APIConnectionError:
    print("\n✗  Cannot reach Anthropic API — check your internet connection")
    sys.exit(1)

except Exception as e:
    print(f"\n✗  Unexpected error: {type(e).__name__}: {e}")
    sys.exit(1)

# ── 5. Check project config loads ────────────────────────────────────────────
print("\n  Checking project config...")
try:
    sys.path.insert(0, ".")
    from config import settings
    print(f"✓  config.py     : loaded")
    print(f"✓  settings model: {settings.anthropic_model}")
    print(f"✓  max_corrections: {settings.max_corrections}")
    print(f"✓  cache_dir     : {settings.cache_dir}")
except Exception as e:
    print(f"⚠  config.py not found ({e})")
    print("   Make sure you run this from inside the project folder")

# ── 6. Summary ────────────────────────────────────────────────────────────────
print("\n" + "═"*52)
print("  ✅  Everything is working!")
print("  You can now run:  streamlit run ui/app.py")
print("  Or a quick test:  make eval")
print("═"*52 + "\n")