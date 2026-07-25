"""Reddit — read-only research channel (spec Section 5.3: official API via PRAW,
OAuth app, safe to use within rate limits for trend/pain-point research). Real calls
require REDDIT_CLIENT_ID/REDDIT_CLIENT_SECRET/REDDIT_USER_AGENT in .env; without them
this returns clearly-labeled mock data so the rest of the pipeline is exercisable today.
"""
import os

from integrations.base import has_credentials, reddit_limiter

_CRED_VARS = ("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USER_AGENT")

_MOCK_THREADS = [
    "[MOCK] r/homeschool: 'Is there a printable that tracks reading minutes AND lets my "
    "ADHD kid check things off without a meltdown? Everything I find is either too babyish "
    "or too much text.'",
    "[MOCK] r/Etsy: 'Every wedding welcome sign template looks the same. Would pay extra "
    "for something that isn't Canva-default script font #4.'",
    "[MOCK] r/smallbusiness: 'Anyone know a good invoice template for freelancers that "
    "handles partial deposits? Spent an hour last night hacking one together in Sheets.'",
]


def fetch_pain_point_threads(subreddits: tuple[str, ...] = ("smallbusiness", "Etsy", "homeschool"),
                              limit: int = 3) -> list[str]:
    if not has_credentials(*_CRED_VARS):
        return _MOCK_THREADS[:limit]

    reddit_limiter.before_call()
    try:
        import praw  # imported lazily so the dependency is only required once real creds exist

        reddit = praw.Reddit(
            client_id=os.environ["REDDIT_CLIENT_ID"],
            client_secret=os.environ["REDDIT_CLIENT_SECRET"],
            user_agent=os.environ["REDDIT_USER_AGENT"],
        )
        threads = []
        for subreddit_name in subreddits:
            for submission in reddit.subreddit(subreddit_name).hot(limit=limit):
                threads.append(f"r/{subreddit_name}: {submission.title}\n{submission.selftext[:500]}")
        reddit_limiter.record_success()
        return threads[:limit]
    except Exception:
        reddit_limiter.record_failure()
        raise
