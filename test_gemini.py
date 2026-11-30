"""Optional live smoke test. Run explicitly with python test_gemini.py."""
from google.genai.errors import APIError
from httpx import TimeoutException

from agents import GeminiConfigurationError, build_gemini_llm


def main():
    try:
        response = build_gemini_llm().call("Reply with the word OK.")
    except GeminiConfigurationError as exc:
        raise SystemExit(str(exc)) from None
    except APIError as exc:
        raise SystemExit(f"Gemini request failed with HTTP {exc.code}.") from None
    except TimeoutException:
        raise SystemExit("Gemini did not respond in time.") from None

    if not isinstance(response, str) or not response.strip():
        raise SystemExit("Gemini returned no text.")
    print(f"Gemini returned text: {response.strip()}")


if __name__ == "__main__":
    main()
