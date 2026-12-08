def trend(past_grade, current_grade):
    diff = current_grade - past_grade
    if past_grade == 0:
        percent = None
    else:
        percent = (current_grade / past_grade - 1) * 100

    if diff > 0.5:
        return "UP", percent
    elif diff < -0.5:
        return "DOWN", percent
    else:
        return "STABLE", percent

trend_str, trend_percent = trend(0, 8)

