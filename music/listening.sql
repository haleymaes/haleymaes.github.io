-- SELECT * FROM Replay, part two: every play, from Apple's privacy export (SQLite)
-- One table, play_events, built from "Apple Music Play Activity.csv" by
-- music/build_listening_data.py. IP addresses, locations, device IDs and
-- account numbers are dropped before anything is loaded.
-- Each block below is one question; the page shows them as written here.

-- name: clean
-- One row per finished play, in my local time. A play can't outlast the song:
-- in February 2026 a Sonos speaker logged single songs as 60-90 hour plays,
-- so every play is kept but capped at the song's length.
CREATE TABLE listens AS
SELECT datetime(substr(start_ts_utc, 1, 19), utc_offset_s || ' seconds') AS local_ts,
       song,
       album,
       end_reason,
       container_type,
       shuffle,
       media_ms,
       CASE WHEN media_ms > 0 THEN MIN(play_ms, media_ms) ELSE play_ms END AS play_ms,
       play_ms                                                              AS logged_ms,
       end_reason = 'TRACK_SKIPPED_FORWARDS'                                AS skipped
FROM play_events
WHERE event_type = 'PLAY_END'
  AND media_type = 'AUDIO'
  AND start_ts_utc <> ''
  AND play_ms > 0;

-- name: listening_overview
SELECT COUNT(*)                                  AS listens,
       substr(MIN(local_ts), 1, 10)              AS first_day,
       substr(MAX(local_ts), 1, 10)              AS last_day,
       ROUND(SUM(play_ms) / 3600000.0)           AS hours,
       SUM(skipped)                              AS skips
FROM listens;

-- name: vs_replay
-- Does the export agree with Replay? Replay's minutes are typed in from the app
-- (the same numbers as question 05); 2026 is January to October on both sides.
WITH replay (period, replay_minutes) AS (
  VALUES ('2023', 44767), ('2024', 35538), ('2025', 41848), ('2026, Jan–Oct', 48272)
),
export AS (
  SELECT CASE WHEN substr(local_ts, 1, 4) = '2026' THEN '2026, Jan–Oct'
              ELSE substr(local_ts, 1, 4) END AS period,
         ROUND(SUM(play_ms) / 60000.0)        AS export_minutes,
         ROUND(SUM(logged_ms) / 60000.0)      AS uncapped_minutes
  FROM listens
  WHERE local_ts < '2026-11-01'
  GROUP BY 1
)
SELECT period,
       export_minutes,
       uncapped_minutes,
       replay_minutes,
       ROUND(100.0 * (export_minutes - replay_minutes) / replay_minutes, 1) AS pct_diff
FROM replay
JOIN export USING (period)
ORDER BY period;

-- name: sonos
-- The glitch: how many plays ran past the end of their song in February 2026,
-- and what the month looks like before and after the cap.
SELECT SUM(logged_ms > media_ms)                       AS plays_capped,
       ROUND(MAX(logged_ms) / 3600000.0, 1)            AS longest_logged_hours,
       ROUND(SUM(logged_ms) / 60000.0)                 AS logged_minutes,
       ROUND(SUM(play_ms) / 60000.0)                   AS capped_minutes,
       5218                                            AS replay_minutes
FROM listens
WHERE local_ts LIKE '2026-02%';

-- name: november
-- November 2026 is only partly in the export: the download stops on the 22nd.
-- Replay counts the whole month, so compare the pace, projected to 30 days.
SELECT ROUND(SUM(play_ms) / 60000.0)                                     AS export_minutes,
       MAX(local_ts)                                                     AS last_play,
       ROUND(julianday(MAX(local_ts)) - julianday('2026-11-01'), 1)      AS days_covered,
       ROUND(SUM(play_ms) / 60000.0
             / (julianday(MAX(local_ts)) - julianday('2026-11-01')) * 30) AS projected_minutes,
       3247                                                              AS replay_minutes
FROM listens
WHERE local_ts >= '2026-11-01';

-- name: minutes_by_year_all
-- Every year in the export. 2020 starts in August and 2026 stops in November.
SELECT CAST(substr(local_ts, 1, 4) AS INTEGER)              AS year,
       ROUND(SUM(play_ms) / 60000.0)                        AS minutes,
       COUNT(DISTINCT substr(local_ts, 1, 7))               AS months
FROM listens
GROUP BY 1
ORDER BY 1;

-- name: by_hour
-- Share of all listening minutes by hour of the day.
SELECT CAST(strftime('%H', local_ts) AS INTEGER)                          AS hour,
       ROUND(100.0 * SUM(play_ms) / (SELECT SUM(play_ms) FROM listens), 1) AS pct_of_minutes
FROM listens
GROUP BY 1
ORDER BY 1;

-- name: by_weekday
-- Share of all listening minutes by day of the week (0 = Sunday).
SELECT CAST(strftime('%w', local_ts) AS INTEGER)                          AS weekday,
       ROUND(100.0 * SUM(play_ms) / (SELECT SUM(play_ms) FROM listens), 1) AS pct_of_minutes
FROM listens
GROUP BY 1
ORDER BY 1;

-- name: skip_speed
-- How far into a song I am when I skip it.
SELECT CASE WHEN play_ms <   5000 THEN 1
            WHEN play_ms <  10000 THEN 2
            WHEN play_ms <  30000 THEN 3
            WHEN play_ms <  60000 THEN 4
            WHEN play_ms < 120000 THEN 5
            ELSE 6 END                                                   AS bucket,
       COUNT(*)                                                          AS skips,
       ROUND(100.0 * COUNT(*) / (SELECT SUM(skipped) FROM listens), 1)   AS pct_of_skips
FROM listens
WHERE skipped
GROUP BY 1
ORDER BY 1;

-- name: skip_median
-- The middle skip, and the share that came after the song's halfway point.
WITH s AS (
  SELECT play_ms, media_ms,
         ROW_NUMBER() OVER (ORDER BY play_ms) AS rn,
         COUNT(*) OVER ()                     AS n
  FROM listens
  WHERE skipped
)
SELECT ROUND((SELECT play_ms FROM s WHERE rn = (n + 1) / 2) / 1000.0, 1) AS median_seconds,
       ROUND(100.0 * SUM(media_ms > 0 AND play_ms * 2 > media_ms) / COUNT(*), 1) AS pct_after_halfway
FROM s;

-- name: shuffle
-- Skip rate with shuffle on and off.
SELECT CASE shuffle WHEN 'SHUFFLE_ON' THEN 'Shuffle on' ELSE 'Shuffle off' END AS mode,
       COUNT(*)                         AS listens,
       ROUND(100.0 * AVG(skipped), 1)   AS skip_rate
FROM listens
WHERE shuffle IN ('SHUFFLE_ON', 'SHUFFLE_OFF')
GROUP BY 1
ORDER BY skip_rate DESC;

-- name: shuffle_by_year
-- As shuffle went, so did skips.
SELECT CAST(substr(local_ts, 1, 4) AS INTEGER)               AS year,
       ROUND(100.0 * AVG(shuffle = 'SHUFFLE_ON'), 1)         AS pct_shuffled,
       ROUND(100.0 * AVG(skipped), 1)                        AS skip_rate
FROM listens
GROUP BY 1
ORDER BY 1;

-- name: alarm
-- Which plays were my alarm going off? A wake-up slot is the same song starting
-- at the same minute between 4 and 10 am on at least three different mornings,
-- usually ended by a pause. Every play in a slot is an alarm, and so is each
-- play straight after it that's the same song again within an hour (snooze, or
-- a second alarm). Nothing else in the morning is touched.
CREATE TABLE play_order AS
SELECT rowid                                    AS id,
       song,
       substr(local_ts, 1, 10)                  AS day,
       strftime('%H:%M', local_ts)              AS hm,
       end_reason,
       LAG(rowid) OVER (ORDER BY local_ts)      AS prev_id,
       (julianday(local_ts) - julianday(LAG(local_ts) OVER (ORDER BY local_ts))) * 1440 AS gap_min
FROM listens;
CREATE TABLE alarm_plays AS
WITH RECURSIVE slots AS (
  SELECT song, hm
  FROM play_order
  WHERE hm BETWEEN '04:00' AND '09:59'
  GROUP BY song, hm
  HAVING COUNT(DISTINCT day) >= 3
     AND AVG(end_reason = 'PLAYBACK_MANUALLY_PAUSED') >= 0.5
),
rings (id, song) AS (
  SELECT p.id, p.song FROM play_order AS p JOIN slots USING (song, hm)
  UNION
  SELECT p.id, p.song
  FROM play_order AS p
  JOIN rings AS r ON p.prev_id = r.id AND p.song = r.song
  WHERE p.gap_min <= 60 AND p.hm BETWEEN '04:00' AND '10:59'
)
SELECT id, song FROM rings;

-- name: alarm_summary
SELECT COUNT(*)                                       AS alarm_plays,
       COUNT(DISTINCT p.day)                          AS mornings,
       COUNT(DISTINCT a.song)                         AS songs,
       ROUND(SUM(l.play_ms) / 60000.0)                AS minutes
FROM alarm_plays AS a
JOIN play_order AS p USING (id)
JOIN listens AS l ON l.rowid = a.id;

-- name: alarm_songs
-- The songs I wake up to, and the minute each one rang most often.
WITH by_minute AS (
  SELECT a.song, p.hm, COUNT(*) AS n,
         ROW_NUMBER() OVER (PARTITION BY a.song ORDER BY COUNT(*) DESC) AS rn
  FROM alarm_plays AS a JOIN play_order AS p USING (id)
  GROUP BY a.song, p.hm
)
SELECT a.song,
       COUNT(*)                     AS alarm_plays,
       COUNT(DISTINCT p.day)        AS mornings,
       (SELECT hm FROM by_minute AS b WHERE b.song = a.song AND rn = 1) AS usual_time
FROM alarm_plays AS a
JOIN play_order AS p USING (id)
GROUP BY a.song
ORDER BY alarm_plays DESC;

-- name: true_top
-- My true most played: plays of 30 seconds or more, with and without the
-- alarms. A song is its title plus album, so Kenny Chesney's "All the Pretty
-- Girls" and KALEO's are two songs. The artist comes from the daily track list
-- ("Artist - Song"); where two artists share a title, the one I played more wins.
WITH counted AS (
  SELECT l.song, l.album,
         COUNT(*)                                                  AS with_alarm,
         SUM(l.rowid NOT IN (SELECT id FROM alarm_plays))          AS plays
  FROM listens AS l
  WHERE l.play_ms >= 30000
  GROUP BY l.song, l.album
),
ranked AS (
  SELECT *, RANK() OVER (ORDER BY plays DESC)      AS true_rank,
            RANK() OVER (ORDER BY with_alarm DESC) AS alarm_rank
  FROM counted
),
artists AS (
  SELECT substr(track_description, 1, length(track_description) - length(r.song) - 3) AS artist,
         r.song,
         ROW_NUMBER() OVER (PARTITION BY r.song ORDER BY SUM(d.play_count) DESC) AS rn
  FROM ranked AS r
  JOIN daily_tracks AS d ON d.track_description LIKE '% - ' || r.song
  WHERE r.alarm_rank <= 10 OR r.true_rank <= 10
  GROUP BY track_description, r.song
)
SELECT r.song, a.artist, r.plays, r.with_alarm, r.true_rank, r.alarm_rank
FROM ranked AS r
LEFT JOIN artists AS a ON a.song = r.song AND a.rn = 1
WHERE r.true_rank <= 10 OR r.alarm_rank <= 10
ORDER BY r.true_rank, r.alarm_rank;
