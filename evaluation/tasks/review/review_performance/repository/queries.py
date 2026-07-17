class User:
    def __init__(self, id, name):
        self.id = id
        self.name = name


class Order:
    def __init__(self, id, user_id, total):
        self.id = id
        self.user_id = user_id
        self.total = total


_USERS = [User(i, f"User{i}") for i in range(1, 101)]
_ORDERS = [Order(i, (i % 10) + 1, float(i * 10)) for i in range(1, 1001)]


def get_users_with_orders() -> list:
    results = []
    for user in _USERS:
        user_orders = []
        for order in _ORDERS:
            if order.user_id == user.id:
                user_orders.append(order)
        results.append({"user": user.name, "orders": user_orders})
    return results
