import pytest
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from tovarish_major import app

@pytest.fixture
def client():
    app.config['TESTING'] = True
    with app.test_client() as client:
        yield client

def test_filter_ok(client):
    resp = client.post('/filter', json={'message': 'Привет, как дела?'})
    assert resp.status_code == 200
    assert resp.json['approved'] == True

def test_filter_block_hard(client):
    resp = client.post('/filter', json={'message': 'Ты путлер'})
    assert resp.status_code == 200
    assert resp.json['approved'] == False

def test_filter_context_vegetable(client):
    # Укроп как овощ – разрешён
    resp = client.post('/filter', json={'message': 'Купи пожалуйста укроп'})
    assert resp.status_code == 200
    assert resp.json['approved'] == True

def test_filter_context_insult(client):
    # С негативным контекстом – блокировка
    resp = client.post('/filter', json={'message': 'Ах ты проклятый укроп'})
    assert resp.status_code == 200
    assert resp.json['approved'] == False

def test_chat(client):
    resp = client.post('/chat', json={'message': 'Привет'})
    assert resp.status_code == 200
    assert 'reply' in resp.json
    assert isinstance(resp.json['reply'], str)