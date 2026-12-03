# Factory Optimizer — финальная версия

Python 3.13 (проверочная среда). Распакуйте архив целиком, из корня выполните `pip install -r requirements.txt`. Обученный XGBoost и его кодировщик уже включены, обучение не требуется. Загружайте только доверенные joblib-файлы.

## Вызов из backend/frontend (Python)

```python
from main import optimize_factory
result = optimize_factory('Steel', 1, seed=42)
```

`target` — точное название из каталога, `quantity` — положительное целое, `seed` — необязательное целое (по умолчанию случайный). Функция синхронная, без input(); для веб-сервера вызывайте вне UI/event-loop. Пишет диагностический лог в stdout. Неверный ввод или невозможный производственный граф вызывает ValueError; отсутствие валидной расстановки после 250 попыток возвращает verified=false, reason=PBC_NO_VALID_LAYOUT, пустые modules/conveyors, score=null. Ошибки модели не скрываются.

Формат существующего pack_candidate сохранён: modules [{id,type,unit,material,X,Y,length,width,rotation}], conveyors [{from,to,path,rate}], score. Координаты 1..70, X — столбец, Y — строка; length/width — исходные размеры до поворота, rotation — градусы. path — список пар [x,y], rate — точная дробь в ед./мин в виде строки. Пересечения определяются по общим клеткам путей. Дополнительные поля: target, quantity, seed, verified, attempts, candidate_count, pbc_score, conveyor_length, bounding_area, pbc_seconds, total_seconds, optimization_stats.SA_ML. JSON: `json.dumps(result, ensure_ascii=False, allow_nan=False)`. Согласование дополнительной оболочки с фронтендом ещё требуется.

CLI: `python main.py Steel 1 --seed 42 --output result.json`. Для ручного запуска откройте main.ipynb в корне; в Colab распакуйте ZIP, перейдите в каталог проекта и установите requirements.txt. Google Drive не требуется.

PBC: до 25 уникальных кандидатов, максимум 250 попыток; если найден хотя бы один, запускается SA + XGBoost (7000 попыток), затем проверяется до пяти кандидатов. Принимается первый валидный со строго меньшим фактическим Score; иначе возвращается лучший PBC. HC и обычный SA остаются в core, но финальный режим их не вызывает. Датасеты и ноутбуки обучения хранятся отдельно в исследовательской версии. Изменение config.py несовместимо с возобновлением старых manifest генератора; для этого используйте предыдущий архив.
