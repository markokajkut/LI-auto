#!/usr/bin/env python3
"""
LinkedIn 2FA Code Submission Script

This script allows you to submit a 2FA verification code to the LinkedIn microservice
when your campaign is waiting for 2FA verification.

After successful 2FA, cookies are automatically saved for future logins.

Usage:
    python scripts/submit_2fa.py <session_key> <2fa_code>
    
Example:
    python scripts/submit_2fa.py 1 123456
    
Where:
    - session_key: The outreach profile ID (typically shown in the campaign logs)
    - 2fa_code: The 6-digit verification code from your SMS or authenticator app
"""

import sys
import requests
import json
from typing import Optional

LINKEDIN_SERVICE_URL = "http://localhost:5001"


def submit_2fa_code(session_key: str, code: str, service_url: str = LINKEDIN_SERVICE_URL) -> dict:
    """
    Submit 2FA verification code to the LinkedIn microservice.
    
    Args:
        session_key: The session key (outreach profile ID)
        code: The 2FA verification code
        service_url: Base URL of the LinkedIn microservice
        
    Returns:
        dict: Response from the API
    """
    url = f"{service_url}/session/{session_key}/submit-2fa"
    payload = {"code": code}
    
    try:
        print(f":closed_lock_with_key: Submitting 2FA code to session {session_key}...")
        response = requests.post(url, json=payload, timeout=30)
        
        try:
            result = response.json()
        except json.JSONDecodeError:
            result = {"error": f"Invalid JSON response: {response.text}"}
        
        if response.status_code == 200:
            print(":white_check_mark: Success! 2FA verification completed.")
            print(f"   Message: {result.get('message', 'N/A')}")
            
            try:
                print(":floppy_disk: Checking session cookies...")
                cookies_response = requests.get(f"{service_url}/session/{session_key}/cookies", timeout=10)
                user_agent_response = requests.get(f"{service_url}/session/{session_key}/user-agent", timeout=10)
                
                if cookies_response.status_code == 200 and user_agent_response.status_code == 200:
                    cookies_data = cookies_response.json()
                    ua_data = user_agent_response.json()
                    print(":white_check_mark: Cookies available!")
                    print("   Note: Cookies will be automatically saved by the campaign system.")
                    print("   Future logins will reuse these cookies to avoid 2FA.")
            except Exception as e:
                print(f":warning:  Could not retrieve cookies (this is OK, they'll be saved when campaign completes): {e}")
            
            return result
        elif response.status_code == 202:
            print(":white_check_mark: 2FA code accepted! Waiting for verification...")
            print(f"   Message: {result.get('message', 'N/A')}")
            return result
        else:
            print(f":x: Error (HTTP {response.status_code})")
            print(f"   Message: {result.get('message', result.get('error', 'Unknown error'))}")
            return result
            
    except requests.exceptions.ConnectionError:
        error_msg = f"Connection error - is the LinkedIn service running at {service_url}?"
        print(f":x: {error_msg}")
        return {"status": "error", "error": error_msg}
    except requests.exceptions.Timeout:
        error_msg = "Request timeout - service may be busy"
        print(f":x: {error_msg}")
        return {"status": "error", "error": error_msg}
    except Exception as e:
        error_msg = f"Unexpected error: {e}"
        print(f":x: {error_msg}")
        return {"status": "error", "error": error_msg}


def main():
    """Main entry point for the script."""
    if len(sys.argv) < 3:
        print(":x: Error: Missing required arguments\n")
        print(__doc__)
        sys.exit(1)
    
    session_key = sys.argv[1]
    code = sys.argv[2]
    
    service_url = sys.argv[3] if len(sys.argv) > 3 else LINKEDIN_SERVICE_URL
    
    if not code.isdigit():
        print(f":warning:  Warning: 2FA code '{code}' is not all digits - are you sure this is correct?")
        response = input("Continue anyway? (y/n): ")
        if response.lower() != 'y':
            print("Aborted.")
            sys.exit(0)
    
    if len(code) != 6:
        print(f":warning:  Warning: 2FA code is {len(code)} digits (expected 6) - are you sure this is correct?")
        response = input("Continue anyway? (y/n): ")
        if response.lower() != 'y':
            print("Aborted.")
            sys.exit(0)
    
    result = submit_2fa_code(session_key, code, service_url)
    
    if result.get("status") in ["success", "awaiting_2fa"]:
        print("\n:white_check_mark: Your campaign should resume automatically now!")
        print("   Check the logs with: docker-compose -f docker-compose.dev.yml logs -f celery")
        sys.exit(0)
    else:
        print("\n:x: 2FA submission failed. Please check the error message above and try again.")
        sys.exit(1)


if __name__ == "__main__":
    main()