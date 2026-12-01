def fibonacci(n):
    """Return a list of the first n Fibonacci numbers."""
    nums = []
    a, b = 0, 1
    for _ in range(n):
        nums.append(a)
        a, b = b, a + b
    return nums


if __name__ == "__main__":
    for num in fibonacci(15):
        print(num)
