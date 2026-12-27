
import asyncio

from agent.genie import request_groq, GROQ_MODEL


async def main():
    print("\nTesting Groq API connection...")
    print("Model:", GROQ_MODEL)

    messages = [
        {
            "role": "user",
            "content": "Reply with exactly: Twiggy Genie is connected."
        }
    ]

    try:
        response = await request_groq(messages, [])

        answer = response["choices"][0]["message"]["content"]

        print("\nGroq API connection successful!")
        print("Model response:", answer)

    except Exception as exc:
        print("\nGroq API connection failed.")
        print("Error:", str(exc))


if __name__ == "__main__":
    asyncio.run(main())
