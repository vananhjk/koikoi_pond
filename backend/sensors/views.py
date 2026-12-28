from datetime import datetime, time, timedelta
import csv
import json
import math
import os
import threading
import requests
from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone
from .models import SensorData, UserDevice

DEFAULT_DEVICE_ID = 'KOI_POND_01'
MAX_HISTORY_ROWS = 200
TELEGRAM_ALERT_COOLDOWN_SEC = int(os.environ.get('TELEGRAM_ALERT_COOLDOWN_SEC', '120'))
LAB_DISABLE_TELEGRAM = os.environ.get('LAB_DISABLE_TELEGRAM', '0') == '1'

_telegram_lock = threading.Lock()
_last_telegram_alert_ts = {}


@login_required(login_url='/accounts/login/')
def index(request):
    return render(request, 'sensors/dashboard.html')


def _to_finite_float(val):
    if val is None or isinstance(val, bool) or val == "":
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _evaluate_values(temperature, ph, turbidity, tds):
    t = float(temperature)
    ph_val = float(ph)
    turb = float(turbidity)
    tds_val = float(tds)

    if t < 15.0:
        temp_state = {'level': 'danger', 'label': 'Đỏ - Vượt ngưỡng', 'note': 'Nước quá lạnh (< 15°C)'}
    elif t > 30.0:
        temp_state = {'level': 'danger', 'label': 'Đỏ - Vượt ngưỡng', 'note': 'Nước quá nóng (> 30°C)'}
    elif (15.0 <= t < 20.0) or (28.0 < t <= 30.0):
        temp_state = {'level': 'warning', 'label': 'Vàng - Đáng báo động', 'note': 'Cận biên nhiệt độ (15-20°C hoặc 28-30°C)'}
    else:
        temp_state = {'level': 'normal', 'label': 'Xanh lá - An toàn', 'note': 'Nhiệt độ tối ưu (20-28°C)'}

    if ph_val < 6.0:
        ph_state = {'level': 'danger', 'label': 'Đỏ - Vượt ngưỡng', 'note': 'Nước bị axit (< 6.0)'}
    elif ph_val > 8.0:
        ph_state = {'level': 'danger', 'label': 'Đỏ - Vượt ngưỡng', 'note': 'Nước bị kiềm (> 8.0)'}
    elif (6.0 <= ph_val < 6.5) or (7.5 < ph_val <= 8.0):
        ph_state = {'level': 'warning', 'label': 'Vàng - Đáng báo động', 'note': 'Cận biên pH (6.0-6.5 hoặc 7.5-8.0)'}
    else:
        ph_state = {'level': 'normal', 'label': 'Xanh lá - An toàn', 'note': 'pH tối ưu (6.5-7.5)'}

    if turb > 50.0:
        turb_state = {'level': 'danger', 'label': 'Đỏ - Vượt ngưỡng', 'note': 'Cảnh báo chất lượng nước (> 50 NTU)'}
    elif 25.0 <= turb <= 50.0:
        turb_state = {'level': 'warning', 'label': 'Vàng - Đáng báo động', 'note': 'Cảnh báo chất lượng nước (25-50 NTU)'}
    else:
        turb_state = {'level': 'normal', 'label': 'Xanh lá - An toàn', 'note': 'Độ đục an toàn (< 25 NTU)'}

    if tds_val > 500.0:
        tds_state = {'level': 'danger', 'label': 'Đỏ - Vượt ngưỡng', 'note': 'Cảnh báo chất lượng nước và độ dẫn điện (> 500 ppm)'}
    elif (tds_val < 100.0) or (400.0 < tds_val <= 500.0):
        tds_state = {'level': 'warning', 'label': 'Vàng - Đáng báo động', 'note': 'Cảnh báo chất lượng nước và độ dẫn điện (<100 hoặc 400-500 ppm)'}
    else:
        tds_state = {'level': 'normal', 'label': 'Xanh lá - An toàn', 'note': 'TDS an toàn (100-400 ppm)'}

    statuses = {
        'temperature': temp_state,
        'ph': ph_state,
        'turbidity': turb_state,
        'tds': tds_state,
    }
    levels = [s['level'] for s in statuses.values()]
    if 'danger' in levels:
        severity = 'danger'
    elif 'warning' in levels:
        severity = 'warning'
    else:
        severity = 'normal'

    return statuses, severity


def _should_send_telegram(device_id, cooldown_sec=TELEGRAM_ALERT_COOLDOWN_SEC):
    now_ts = timezone.now().timestamp()
    with _telegram_lock:
        last_ts = _last_telegram_alert_ts.get(device_id, 0.0)
        if now_ts - last_ts < cooldown_sec:
            return False
        _last_telegram_alert_ts[device_id] = now_ts
        return True


def send_telegram_alert(device_id, temp, ph, tds, turb, severity, statuses):
    if LAB_DISABLE_TELEGRAM:
        return False

    bot_token = os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()
    chat_id = os.environ.get('TELEGRAM_CHAT_ID', '').strip()
    if not bot_token or not chat_id:
        return False

    if not _should_send_telegram(device_id):
        return False

    header = '🚨 CẢNH BÁO NGUY HIỂM' if severity == 'danger' else '⚠️ CẢNH BÁO CHẤT LƯỢNG NƯỚC'
    abnormal_notes = [
        f"- {name}: {state['note']}"
        for name, state in statuses.items()
        if state['level'] != 'normal'
    ]
    abnormal_block = '\n'.join(abnormal_notes) if abnormal_notes else '- Vượt ngưỡng vận hành'

    message = (
        f"{header} - {device_id}\n"
        f"• Nhiệt độ: {temp:.2f} °C\n"
        f"• pH: {ph:.1f}\n"
        f"• TDS: {tds:.1f} ppm\n"
        f"• Độ đục: {turb:.1f} NTU\n"
        f"Chi tiết:\n{abnormal_block}"
    )

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    try:
        resp = requests.post(
            url,
            json={'chat_id': chat_id, 'text': message},
            timeout=5
        )
        return resp.status_code == 200
    except Exception:
        return False


@csrf_exempt
def api_upload_data(request):
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Only POST method allowed'}, status=405)

    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            return JsonResponse({'status': 'error', 'message': 'JSON body must be an object'}, status=400)

        device_id = str(data.get('device_id') or DEFAULT_DEVICE_ID).strip()
        provided_key = request.headers.get('X-Device-Key')

        user_device = UserDevice.objects.filter(device_id=device_id, is_active_sub=True).first()
        if user_device and user_device.api_key:
            if not provided_key or provided_key != user_device.api_key:
                return JsonResponse(
                    {'status': 'error', 'message': 'Invalid or missing X-Device-Key'},
                    status=403
                )

        temp = _to_finite_float(data.get('temperature'))
        ph = _to_finite_float(data.get('ph'))
        turb = _to_finite_float(data.get('turbidity'))
        tds = _to_finite_float(data.get('tds'))

        if None in (temp, ph, turb, tds):
            return JsonResponse(
                {'status': 'error', 'message': 'Missing or invalid numeric sensor values'},
                status=400
            )

        SensorData.objects.create(
            device_id=device_id,
            temperature=temp,
            turbidity=turb,
            tds=tds,
            ph=ph
        )

        statuses, severity = _evaluate_values(temp, ph, turb, tds)
        telegram_sent = False
        if severity in ('warning', 'danger'):
            telegram_sent = send_telegram_alert(device_id, temp, ph, tds, turb, severity, statuses)
        else:
            with _telegram_lock:
                _last_telegram_alert_ts.pop(device_id, None)

        return JsonResponse({
            'status': 'success',
            'message': 'Data saved successfully!',
            'severity': severity,
            'telegram_sent': telegram_sent,
        })
    except json.JSONDecodeError:
        return JsonResponse({'status': 'error', 'message': 'Invalid JSON payload'}, status=400)
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)


def evaluate_four_params(item):
    return _evaluate_values(item.temperature, item.ph, item.turbidity, item.tds)


def _resolve_user_device_id(user):
    device = UserDevice.objects.filter(user=user).only('device_id').first()
    return device.device_id if device and device.device_id else DEFAULT_DEVICE_ID


@login_required(login_url='/accounts/login/')
def get_sensor_data_api(request):
    device_id = _resolve_user_device_id(request.user)

    tz = timezone.get_current_timezone()
    now_local = timezone.localtime(timezone.now(), tz)
    seven_days_ago_local = now_local - timedelta(days=7)

    queryset = SensorData.objects.filter(
        device_id=device_id,
        timestamp__gte=seven_days_ago_local
    ).order_by('-timestamp')

    date_str = request.GET.get('date')
    if date_str:
        try:
            filter_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            if filter_date < seven_days_ago_local.date() or filter_date > now_local.date():
                return JsonResponse([], safe=False)

            day_start = timezone.make_aware(datetime.combine(filter_date, time.min), tz)
            day_end = day_start + timedelta(days=1)
            queryset = queryset.filter(timestamp__gte=day_start, timestamp__lt=day_end)
        except ValueError:
            return JsonResponse({'status': 'error', 'message': 'Invalid date format (YYYY-MM-DD)'}, status=400)

    data_list = []
    for item in queryset[:MAX_HISTORY_ROWS]:
        statuses, severity = evaluate_four_params(item)
        data_list.append({
            'temperature': item.temperature,
            'ph': item.ph,
            'turbidity': item.turbidity,
            'tds': item.tds,
            'timestamp': timezone.localtime(item.timestamp, tz).strftime('%H:%M:%S %d/%m/%Y'),
            'warning': item.is_warning(),
            'severity': severity,
            'message': item.get_warning_message(),
            'parameter_statuses': statuses,
        })

    return JsonResponse(data_list, safe=False)


@login_required(login_url='/accounts/login/')
def api_recent_sensors(request):
    requested_device = (request.GET.get('device_id') or '').strip()
    device_id = requested_device or _resolve_user_device_id(request.user)

    try:
        limit = int(request.GET.get('limit', '200'))
    except ValueError:
        limit = 200
    limit = max(1, min(limit, 500))

    tz = timezone.get_current_timezone()
    qs = SensorData.objects.filter(device_id=device_id).order_by('-id')[:limit]
    rows = list(reversed(list(qs)))

    samples = [
        {
            'id': r.id,
            'device_id': r.device_id,
            'temperature': r.temperature,
            'ph': r.ph,
            'tds': r.tds,
            'turbidity': r.turbidity,
            'timestamp': timezone.localtime(r.timestamp, tz).isoformat() if r.timestamp else None,
        }
        for r in rows
    ]
    return JsonResponse({'device_id': device_id, 'count': len(samples), 'samples': samples})


@login_required(login_url='/accounts/login/')
def export_sensors_csv(request):
    requested_device = (request.GET.get('device_id') or '').strip()
    device_id = requested_device or _resolve_user_device_id(request.user)

    try:
        limit = int(request.GET.get('limit', '150'))
    except ValueError:
        limit = 150
    limit = max(1, min(limit, 1000))

    tz = timezone.get_current_timezone()
    qs = SensorData.objects.filter(device_id=device_id).order_by('-id')[:limit]
    rows = list(reversed(list(qs)))

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{device_id}_samples_{len(rows)}.csv"'
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow(['index', 'id', 'timestamp', 'device_id', 'water_type', 'temperature', 'ph', 'tds', 'turbidity'])

    for idx, r in enumerate(rows, start=1):
        if idx <= 50:
            wtype = 'Water_1'
        elif idx <= 100:
            wtype = 'Water_2'
        else:
            wtype = 'Water_3'
        ts = timezone.localtime(r.timestamp, tz).strftime('%Y-%m-%d %H:%M:%S') if r.timestamp else ''
        writer.writerow([idx, r.id, ts, r.device_id, wtype, r.temperature, r.ph, r.tds, r.turbidity])

    return response


def custom_404_view(request, exception):
    return render(request, 'sensors/404.html', status=404)


def custom_500_view(request):
    return render(request, 'sensors/500.html', status=500)