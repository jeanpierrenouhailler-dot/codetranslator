from client import fetch_status
from stats import deviation

if __name__ == "__main__":
    print(deviation(2.0, 4.0))
    print(fetch_status("https://example.org"))
