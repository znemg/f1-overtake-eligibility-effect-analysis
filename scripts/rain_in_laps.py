import pandas as pd

from f1energy.config import PROJECT_ROOT
PROJECT_DIR = str(PROJECT_ROOT)

weather = pd.read_csv(f"{PROJECT_DIR}/data/raw/2026-Miami Grand Prix-Race-weather.csv")
master = pd.read_csv(f"{PROJECT_DIR}/data/processed/master_laps_metadata.csv", index_col=0)

# 1. 确认Rainfall有没有出现过True,以及是不是连续聚集(真事件) vs 孤立单点(噪声)
rain_rows = weather[weather["Rainfall"] == True]
print(f"Rainfall==True: {len(rain_rows)} / {len(weather)} 行")
print(f"对应的原始行号(看是否连续): {weather.index[weather['Rainfall'] == True].tolist()}")
print(rain_rows[["Time", "AirTemp", "TrackTemp"]])

if len(rain_rows) == 0:
    print("\n没有任何True,这场比赛按weather.csv记录是干的,不用往下查了")
else:
    # 2. TrackTemp有没有在降雨窗口同步下降(独立佐证)
    window_start = rain_rows["Time"].min()
    window_end = rain_rows["Time"].max()
    before = weather[weather["Time"] < window_start].tail(10)
    after = weather[weather["Time"] > window_end].head(10)
    print(f"\n降雨窗口前TrackTemp: {before['TrackTemp'].tolist()}")
    print(f"降雨窗口后TrackTemp: {after['TrackTemp'].tolist()}")

    # 3. 换算成对应第几圈
    master["LapStartTime"] = pd.to_timedelta(master["LapStartTime"])
    laps_around_rain = master[
        (master["LapStartTime"] >= window_start - pd.Timedelta(minutes=5))
        & (master["LapStartTime"] <= window_end + pd.Timedelta(minutes=5))
    ]
    print(f"\n降雨窗口前后±5分钟对应的圈:")
    print(laps_around_rain[["Driver", "LapNumber", "LapStartTime"]].sort_values("LapNumber"))

    # 4. 最硬的独立证据:这段时间附近有没有人换上wet胎
    if len(laps_around_rain) > 0:
        lo, hi = laps_around_rain["LapNumber"].min(), laps_around_rain["LapNumber"].max()
        compound_check = master[master["LapNumber"].between(lo - 2, hi + 2)]
        print(f"\n对应圈数附近(±2圈)的Compound分布:")
        print(compound_check.groupby("LapNumber")["Compound"].value_counts())


print("weather['Time']范围:", weather["Time"].min(), "到", weather["Time"].max())
print("master['LapStartTime']范围:", master["LapStartTime"].min(), "到", master["LapStartTime"].max())
print("\nweather['Time']样例:", weather["Time"].head(3).tolist())
print("master['LapStartTime']样例:", master["LapStartTime"].head(3).tolist())