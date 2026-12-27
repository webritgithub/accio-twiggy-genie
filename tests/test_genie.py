
import asyncio
import secrets
import traceback
import httpx

from agent.genie import chat_with_genie

API_URL = "http://127.0.0.1:8000"


async def main():
    print("\nTesting Twiggy Genie + Groq + MCP...")

    # Generate a unique test account
    user_id = "genie_test_" + secrets.token_hex(4)
    password = "TwiggyTest@" + secrets.token_hex(8)

    async with httpx.AsyncClient(timeout=30.0) as client:

        # Step 1: Register
        register = await client.post(
            f"{API_URL}/auth/register",
            json={
                "user_id": user_id,
                "password": password
            }
        )

        print("Registration:", register.status_code)

        if register.status_code != 200:
            print("Registration failed:", register.text)
            return

        # Step 2: Login
        login = await client.post(
            f"{API_URL}/auth/login",
            json={
                "user_id": user_id,
                "password": password
            }
        )

        print("Login:", login.status_code)

        if login.status_code != 200:
            print("Login failed:", login.text)
            return

        access_token = login.json()["access_token"]

        # Step 3: Save user profile
        profile = await client.post(
            f"{API_URL}/profiles",
            headers={
                "Authorization": f"Bearer {access_token}"
            },
            json={
                "user_id": user_id,
                "diet": "vegetarian",
                "allergens": [],
                "city": "Mumbai",
                "budget": 1000,
                "jain_friendly": False
            }
        )

        print("Profile creation:", profile.status_code)

        if profile.status_code != 200:
            print("Profile creation failed:", profile.text)
            return

        print("User profile saved successfully.")

    # Step 4: Test Genie with Groq and MCP
    try:
        result = await chat_with_genie(
            message=(
                "I want to order 2 Idli Sambar (Regular) "
                "from Desi Kitchen 74 in Mumbai. "
                "My test delivery address is "
                "123 Test Street, Andheri East, Mumbai 400069. "
                "Add them to my cart and show me the checkout preview. "
                "Do not place the order."
            ),
            access_token=access_token
        )

        print("\nGenie response:")
        print(result["response"])

        print("\nTool calls:")

        for tool in result.get("tool_calls", []):
            print(tool)

        print("\nGenie test completed.")

    except Exception as exc:
        print("\nGenie test failed:")
        print("Error type:", type(exc).__name__)
        print("Error message:", str(exc))

        print("\nFull traceback:")
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())
