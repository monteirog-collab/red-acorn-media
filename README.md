# Red Acorn media

Public slide images for scheduled social posts (Buffer pulls them from here). One folder per content week.

## Outlier finder (research/outliers)

Weekly GitHub Action (Mondays 05:17 UTC) that scrapes recent posts of ~30 small creators (under 50k followers) in and around the preparedness niche via the ScrapeCreators API, and flags posts that did far better than the creator's own median or follower count. Results land in `research/outliers/runs/<week>.json`; a weekly Claude review turns them into a report on hooks and formats worth testing.

- `watchlist.json`: creators and search keywords. Discovery (monthly) adds small accounts found by keyword search and promotes the best ones until 30 are watched.
- Needs the repository secret `SCRAPECREATORS_API_KEY`. About 70 credits per week (~$0.13 on the $47 pack).
