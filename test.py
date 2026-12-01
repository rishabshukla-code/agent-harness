"""Demo script: a small library management system with tests."""

from dataclasses import dataclass, field


@dataclass
class Book:
    title: str
    author: str
    year: int
    available: bool = True


@dataclass
class Member:
    name: str
    borrowed: list = field(default_factory=list)


class Library:
    def __init__(self):
        self.books = {}
        self.members = {}

    def add_book(self, book):
        if book.title in self.books:
            raise ValueError(f"Book '{book.title}' already exists")
        self.books[book.title] = book

    def add_member(self, name):
        if name in self.members:
            raise ValueError(f"Member '{name}' already exists")
        self.members[name] = Member(name)
        return self.members[name]

    def borrow(self, member_name, title):
        member = self.members[member_name]
        book = self.books.get(title)
        if book is None:
            raise KeyError(f"No book titled '{title}'")
        if not book.available:
            return False
        book.available = False
        member.borrowed.append(title)
        return True

    def return_book(self, member_name, title):
        member = self.members[member_name]
        if title not in member.borrowed:
            return False
        member.borrowed.remove(title)
        self.books[title].available = True
        return True

    def available_books(self):
        return [b.title for b in self.books.values() if b.available]

    def books_by_author(self, author):
        return [b.title for b in self.books.values() if b.author == author]

    def oldest_book(self):
        if not self.books:
            return None
        return min(self.books.values(), key=lambda b: b.year).title


def build_sample_library():
    lib = Library()
    lib.add_book(Book("1984", "George Orwell", 1949))
    lib.add_book(Book("Animal Farm", "George Orwell", 1945))
    lib.add_book(Book("Dune", "Frank Herbert", 1965))
    lib.add_book(Book("Pride and Prejudice", "Jane Austen", 1813))
    lib.add_member("Rishab")
    lib.add_member("Alex")
    return lib


def run_tests():
    lib = build_sample_library()
    assert lib.borrow("Rishab", "Dune") is True
    assert lib.borrow("Alex", "Dune") is False
    assert "Dune" not in lib.available_books()
    assert lib.return_book("Rishab", "Dune") is True
    assert lib.return_book("Rishab", "Dune") is False
    assert "Dune" in lib.available_books()
    assert lib.books_by_author("George Orwell") == ["1984", "Animal Farm"]
    assert lib.oldest_book() == "Pride and Prejudice"
    try:
        lib.add_book(Book("Dune", "Frank Herbert", 1965))
        assert False, "Duplicate book should raise ValueError"
    except ValueError:
        pass
    print("All tests passed!")


if __name__ == "__main__":
    run_tests()
    library = build_sample_library()
    print("Available books:", ", ".join(library.available_books()))
    print("Oldest book:", library.oldest_book())
