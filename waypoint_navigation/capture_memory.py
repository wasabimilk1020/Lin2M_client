# -*- coding: utf-8 -*-
"""Best-effort Windows memory diagnostics sampled only at capture startup."""
import ctypes
import time
from datetime import datetime


MIB = 1024**2
DWORD = ctypes.c_uint32
HANDLE = ctypes.c_void_p


def _mib(value):
  return round(value/MIB, 1)


class _PerformanceInfo(ctypes.Structure):
  _fields_ = [('cb', DWORD)] + [
    (name, ctypes.c_size_t) for name in (
      'CommitTotal', 'CommitLimit', 'CommitPeak', 'PhysicalTotal',
      'PhysicalAvailable', 'SystemCache', 'KernelTotal', 'KernelPaged',
      'KernelNonpaged', 'PageSize')
  ] + [(name, DWORD) for name in ('HandleCount', 'ProcessCount', 'ThreadCount')]


def _system_memory():
  info = _PerformanceInfo()
  info.cb = ctypes.sizeof(info)
  get_info = ctypes.WinDLL('psapi', use_last_error=True).GetPerformanceInfo
  get_info.argtypes = (ctypes.POINTER(_PerformanceInfo), DWORD)
  get_info.restype = ctypes.c_int
  if not get_info(ctypes.byref(info), info.cb):
    raise ctypes.WinError(ctypes.get_last_error())
  page = info.PageSize
  return dict(ram_total_mib=_mib(info.PhysicalTotal*page),
              ram_used_mib=_mib((info.PhysicalTotal-info.PhysicalAvailable)*page),
              ram_available_mib=_mib(info.PhysicalAvailable*page),
              commit_used_mib=_mib(info.CommitTotal*page),
              commit_limit_mib=_mib(info.CommitLimit*page))


class _CounterValue(ctypes.Structure):
  # PDH_FMT_COUNTERVALUE with the 64-bit integer member of its union.
  _fields_ = [('status', DWORD), ('value', ctypes.c_int64)]


class _CounterItem(ctypes.Structure):
  _fields_ = [('name', ctypes.c_wchar_p), ('value', _CounterValue)]


def _pdh_function(dll, name, *argtypes):
  func = getattr(dll, name)
  func.argtypes = argtypes
  func.restype = DWORD
  return func


def _check_pdh(status):
  if status:
    raise OSError(f'PDH status 0x{status:08X}')


def _counter_values(get_array, counter):
  size, count = DWORD(), DWORD()
  # 64-bit raw units (bytes), without default scaling or percent cap.
  fmt = 0x00009400
  status = get_array(counter, fmt, ctypes.byref(size), ctypes.byref(count), None)
  if status != 0x800007D2:  # PDH_MORE_DATA
    _check_pdh(status)
  if not size.value:
    raise OSError('PDH returned no adapter data')
  buf = ctypes.create_string_buffer(size.value)
  _check_pdh(get_array(counter, fmt, ctypes.byref(size), ctypes.byref(count), buf))
  items = ctypes.cast(buf, ctypes.POINTER(_CounterItem))
  values = {items[i].name: _mib(items[i].value.value) for i in range(count.value)
            if items[i].value.status in (0, 1) and items[i].value.value >= 0
            and items[i].name}
  if not values:
    raise OSError('PDH returned no valid adapter values')
  return values


def _gpu_adapter_memory():
  pdh = ctypes.WinDLL('pdh')
  open_query = _pdh_function(pdh, 'PdhOpenQueryW', ctypes.c_wchar_p, ctypes.c_size_t,
                             ctypes.POINTER(HANDLE))
  add_counter = _pdh_function(pdh, 'PdhAddEnglishCounterW', HANDLE, ctypes.c_wchar_p,
                              ctypes.c_size_t, ctypes.POINTER(HANDLE))
  collect = _pdh_function(pdh, 'PdhCollectQueryData', HANDLE)
  get_array = _pdh_function(pdh, 'PdhGetFormattedCounterArrayW', HANDLE, DWORD,
                            ctypes.POINTER(DWORD), ctypes.POINTER(DWORD), ctypes.c_void_p)
  close_query = _pdh_function(pdh, 'PdhCloseQuery', HANDLE)
  query = HANDLE()
  counters, adapters, errors = {}, {}, {}
  _check_pdh(open_query(None, 0, ctypes.byref(query)))
  try:
    for key, path in (
      ('dedicated_used_mib', r'\GPU Adapter Memory(*)\Dedicated Usage'),
      ('shared_used_mib', r'\GPU Adapter Memory(*)\Shared Usage'),
    ):
      try:
        counter = HANDLE()
        _check_pdh(add_counter(query, path, 0, ctypes.byref(counter)))
        counters[key] = counter
      except Exception as exc:
        errors[key] = str(exc)
    if counters:
      _check_pdh(collect(query))
    for key, counter in counters.items():
      try:
        for name, value in _counter_values(get_array, counter).items():
          adapters.setdefault(name, {})[key] = value
      except Exception as exc:
        errors[key] = str(exc)
  finally:
    _check_pdh(close_query(query))
  return dict(adapters=adapters, errors=errors)


def _nvidia_memory():
  import pynvml

  devices = []
  pynvml.nvmlInit()
  try:
    for index in range(pynvml.nvmlDeviceGetCount()):
      device = dict(index=index)
      try:
        handle = pynvml.nvmlDeviceGetHandleByIndex(index)
        name = pynvml.nvmlDeviceGetName(handle)
        device['name'] = name.decode(errors='replace') if isinstance(name, bytes) else name
        memory = pynvml.nvmlDeviceGetMemoryInfo(handle)
        device.update(total_mib=_mib(memory.total), used_mib=_mib(memory.used),
                      free_mib=_mib(memory.free))
      except Exception as exc:
        device['error'] = str(exc)
      devices.append(device)
  finally:
    pynvml.nvmlShutdown()
  return devices


def memory_snapshot():
  began = time.perf_counter()
  result = dict(time=datetime.now().isoformat(timespec='milliseconds'))
  errors = {}
  for key, read in (('system', _system_memory),
                    ('windows_gpu', _gpu_adapter_memory),
                    ('nvidia_gpu', _nvidia_memory)):
    try:
      result[key] = read()
    except Exception as exc:
      errors[key] = f'{type(exc).__name__}: {exc}'
  if errors:
    result['errors'] = errors
  result['sample_ms'] = round((time.perf_counter()-began)*1000, 1)
  return result
