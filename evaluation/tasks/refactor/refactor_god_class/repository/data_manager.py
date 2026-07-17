class DataReader:
    """Handles all read operations for the data store."""
    
    def __init__(self, store: dict):
        self._store = store
    
    def read(self, key: str):
        """Read a single value by key."""
        return self._store.get(key)
    
    def load(self, data: dict):
        """Load data into the store."""
        self._store.update(data)
    
    def fetch(self, keys: list) -> dict:
        """Fetch multiple values by keys."""
        return {k: self._store[k] for k in keys if k in self._store}


class DataWriter:
    """Handles all write operations for the data store."""
    
    def __init__(self, store: dict, buffer: list):
        self._store = store
        self._buffer = buffer
    
    def write(self, key: str, value):
        """Write a single key-value pair."""
        self._store[key] = value
    
    def save(self, data: dict):
        """Save multiple key-value pairs."""
        for k, v in data.items():
            self._store[k] = v
    
    def flush(self):
        """Clear both buffer and store."""
        self._buffer.clear()
        self._store.clear()


class DataManager:
    """Facade that delegates read and write operations to specialized classes."""
    
    def __init__(self):
        self._store = {}
        self._buffer = []
        self._reader = DataReader(self._store)
        self._writer = DataWriter(self._store, self._buffer)
    
    def read(self, key: str):
        """Delegate read operation."""
        return self._reader.read(key)
    
    def load(self, data: dict):
        """Delegate load operation."""
        return self._reader.load(data)
    
    def fetch(self, keys: list) -> dict:
        """Delegate fetch operation."""
        return self._reader.fetch(keys)
    
    def write(self, key: str, value):
        """Delegate write operation."""
        return self._writer.write(key, value)
    
    def save(self, data: dict):
        """Delegate save operation."""
        return self._writer.save(data)
    
    def flush(self):
        """Delegate flush operation."""
        return self._writer.flush()
