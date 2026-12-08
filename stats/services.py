def trend(past_grade, current_grade):
    diff = current_grade - past_grade
    if past_grade == 0:
        percent = None
    else:
        percent = round((current_grade / past_grade - 1) * 100, 2)

    if diff > 0.5:
        return "UP", percent
    elif diff < -0.5:
        return "DOWN", percent
    else:
        return "STABLE", percent

