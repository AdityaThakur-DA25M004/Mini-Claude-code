import pytest
from calculator import Calculator


class TestCalculator:
    """Test suite for Calculator class"""

    @pytest.fixture
    def calc(self):
        """Fixture to provide a Calculator instance for each test"""
        return Calculator()

    # Basic Operations Tests
    class TestBasicOperations:
        """Tests for basic arithmetic operations"""

        def test_add_positive_numbers(self, calc):
            """Test adding two positive numbers"""
            assert calc.add(2, 3) == 5

        def test_add_negative_numbers(self, calc):
            """Test adding two negative numbers"""
            assert calc.add(-2, -3) == -5

        def test_add_mixed_signs(self, calc):
            """Test adding numbers with different signs"""
            assert calc.add(5, -3) == 2
            assert calc.add(-5, 3) == -2

        def test_add_zero(self, calc):
            """Test adding zero"""
            assert calc.add(0, 5) == 5
            assert calc.add(5, 0) == 5

        def test_subtract_positive_numbers(self, calc):
            """Test subtracting two positive numbers"""
            assert calc.subtract(10, 3) == 7

        def test_subtract_negative_numbers(self, calc):
            """Test subtracting two negative numbers"""
            assert calc.subtract(-10, -3) == -7

        def test_subtract_mixed_signs(self, calc):
            """Test subtracting numbers with different signs"""
            assert calc.subtract(5, -3) == 8
            assert calc.subtract(-5, 3) == -8

        def test_subtract_zero(self, calc):
            """Test subtracting zero"""
            assert calc.subtract(5, 0) == 5
            assert calc.subtract(0, 5) == -5

        def test_multiply_positive_numbers(self, calc):
            """Test multiplying two positive numbers"""
            assert calc.multiply(4, 5) == 20

        def test_multiply_negative_numbers(self, calc):
            """Test multiplying two negative numbers (result is positive)"""
            assert calc.multiply(-4, -5) == 20

        def test_multiply_mixed_signs(self, calc):
            """Test multiplying numbers with different signs (result is negative)"""
            assert calc.multiply(4, -5) == -20
            assert calc.multiply(-4, 5) == -20

        def test_multiply_by_zero(self, calc):
            """Test multiplying by zero"""
            assert calc.multiply(5, 0) == 0
            assert calc.multiply(0, 5) == 0

        def test_divide_positive_numbers(self, calc):
            """Test dividing two positive numbers"""
            assert calc.divide(10, 2) == 5

        def test_divide_negative_numbers(self, calc):
            """Test dividing two negative numbers"""
            assert calc.divide(-10, -2) == 5

        def test_divide_mixed_signs(self, calc):
            """Test dividing numbers with different signs"""
            assert calc.divide(10, -2) == -5
            assert calc.divide(-10, 2) == -5

    # Division by Zero Tests
    class TestDivisionByZero:
        """Tests for division by zero error handling"""

        def test_divide_by_zero_raises_error(self, calc):
            """Test that dividing by zero raises ZeroDivisionError"""
            with pytest.raises(ZeroDivisionError):
                calc.divide(10, 0)

        def test_divide_by_zero_error_message(self, calc):
            """Test that ZeroDivisionError has the correct message"""
            with pytest.raises(ZeroDivisionError, match="Cannot divide by zero"):
                calc.divide(5, 0)

        def test_divide_zero_by_number(self, calc):
            """Test dividing zero by a number (should work, not raise error)"""
            assert calc.divide(0, 5) == 0

    # Float Precision Tests
    class TestFloatPrecision:
        """Tests for floating-point arithmetic precision"""

        def test_add_floats(self, calc):
            """Test adding floating-point numbers"""
            assert calc.add(1.5, 2.5) == 4.0

        def test_add_float_precision(self, calc):
            """Test floating-point addition with precision"""
            result = calc.add(0.1, 0.2)
            assert pytest.approx(result, rel=1e-9) == 0.3

        def test_subtract_floats(self, calc):
            """Test subtracting floating-point numbers"""
            assert calc.subtract(5.5, 2.2) == pytest.approx(3.3, rel=1e-9)

        def test_multiply_floats(self, calc):
            """Test multiplying floating-point numbers"""
            assert calc.multiply(2.5, 4.0) == 10.0

        def test_multiply_float_precision(self, calc):
            """Test floating-point multiplication with precision"""
            result = calc.multiply(0.1, 0.2)
            assert pytest.approx(result, rel=1e-9) == 0.02

        def test_divide_floats(self, calc):
            """Test dividing floating-point numbers"""
            assert calc.divide(10.0, 4.0) == 2.5

        def test_divide_float_precision(self, calc):
            """Test floating-point division with precision"""
            result = calc.divide(1.0, 3.0)
            assert pytest.approx(result, rel=1e-9) == 0.3333333333

    # Chained Operations Tests
    class TestChainedOperations:
        """Tests for multiple operations in sequence"""

        def test_chained_add_operations(self, calc):
            """Test multiple additions in sequence"""
            result = calc.add(2, 3)
            result = calc.add(result, 4)
            result = calc.add(result, 1)
            assert result == 10

        def test_chained_subtract_operations(self, calc):
            """Test multiple subtractions in sequence"""
            result = calc.subtract(20, 5)
            result = calc.subtract(result, 3)
            result = calc.subtract(result, 2)
            assert result == 10

        def test_chained_multiply_operations(self, calc):
            """Test multiple multiplications in sequence"""
            result = calc.multiply(2, 3)
            result = calc.multiply(result, 2)
            assert result == 12

        def test_chained_divide_operations(self, calc):
            """Test multiple divisions in sequence"""
            result = calc.divide(100, 2)
            result = calc.divide(result, 5)
            assert result == 10

        def test_chained_mixed_operations(self, calc):
            """Test mixed operations in sequence"""
            result = calc.add(10, 5)      # 15
            result = calc.multiply(result, 2)  # 30
            result = calc.subtract(result, 10)  # 20
            result = calc.divide(result, 4)    # 5
            assert result == 5

        def test_chained_mixed_operations_with_floats(self, calc):
            """Test mixed operations with floating-point numbers"""
            result = calc.add(1.5, 2.5)  # 4.0
            result = calc.multiply(result, 2.5)  # 10.0
            result = calc.divide(result, 4.0)  # 2.5
            assert result == 2.5

        def test_complex_expression_simulation(self, calc):
            """Test simulating a complex mathematical expression"""
            # (100 + 50) * 2 / 10 - 5 = 25
            result = calc.add(100, 50)      # 150
            result = calc.multiply(result, 2)  # 300
            result = calc.divide(result, 10)   # 30
            result = calc.subtract(result, 5)  # 25
            assert result == 25
