def validate_order(order: dict) -> None:
    """
    Validates the order structure and all items.
    Raises ValueError if validation fails.
    """
    if "items" not in order:
        raise ValueError("Order must have items")
    if not order["items"]:
        raise ValueError("Order must have at least one item")
    for item in order["items"]:
        if "price" not in item:
            raise ValueError(f"Item {item} missing price")
        if item["price"] < 0:
            raise ValueError(f"Item price cannot be negative")
        if "quantity" not in item:
            raise ValueError("Item missing quantity")
        if item["quantity"] < 1:
            raise ValueError("Item quantity must be at least 1")


def calculate_totals(order: dict) -> dict:
    """
    Calculates subtotal, tax, shipping, and total for the order.
    Returns a dictionary with these values.
    """
    subtotal = 0.0
    for item in order["items"]:
        subtotal += item["price"] * item["quantity"]
    
    tax = subtotal * 0.1
    shipping = 5.0 if subtotal < 50 else 0.0
    total = subtotal + tax + shipping
    
    return {
        "subtotal": subtotal,
        "tax": tax,
        "shipping": shipping,
        "total": total,
    }


def apply_discounts(total: float, order: dict) -> dict:
    """
    Applies coupon codes and loyalty point discounts to the order total.
    Returns a dictionary with discount amount and adjusted total.
    """
    discount = 0.0
    
    # Apply coupon discount
    if order.get("coupon") == "SAVE10":
        discount = total * 0.10
    elif order.get("coupon") == "SAVE20":
        discount = total * 0.20
    
    # Apply loyalty points discount
    if order.get("loyalty_points", 0) > 100:
        discount += 5.0
    
    final_total = total - discount
    
    return {
        "discount": discount,
        "final_total": final_total,
    }


def dispatch_notification(order: dict, final_total: float) -> None:
    """
    Sends email notification to customer with order summary.
    """
    customer = order.get("customer", {})
    email = customer.get("email", "")
    name = customer.get("name", "Customer")
    
    if email:
        message = f"Hi {name}, your order total is ${final_total:.2f}"
        print(f"Sending email to {email}: {message}")


def process_order(order: dict) -> dict:
    """
    Orchestrates the complete order processing workflow.
    Validates, calculates totals, applies discounts, and notifies customer.
    """
    # Validate order
    validate_order(order)
    
    # Calculate totals
    totals = calculate_totals(order)
    
    # Apply discounts
    discount_info = apply_discounts(totals["total"], order)
    
    # Dispatch notification
    dispatch_notification(order, discount_info["final_total"])
    
    # Return complete order summary
    return {
        "subtotal": totals["subtotal"],
        "tax": totals["tax"],
        "shipping": totals["shipping"],
        "discount": discount_info["discount"],
        "total": discount_info["final_total"],
    }
