import ctypes
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from waypoint_navigation import capture_memory as memory


class MemoryTest(unittest.TestCase):
  def test_system_pages_convert_to_mib(self):
    def get_info(ptr, size):
      info = ctypes.cast(ptr, ctypes.POINTER(memory._PerformanceInfo)).contents
      self.assertEqual(size, ctypes.sizeof(info))
      self.assertEqual(info.cb, size)
      info.PageSize = 4096
      info.PhysicalTotal = 32*1024**3//4096
      info.PhysicalAvailable = 5*1024**3//4096
      info.CommitTotal = 28*1024**3//4096
      info.CommitLimit = 48*1024**3//4096
      return 1

    dll = SimpleNamespace(GetPerformanceInfo=Mock(side_effect=get_info))
    with patch.object(ctypes, 'WinDLL', return_value=dll, create=True):
      result = memory._system_memory()
    self.assertEqual(result, dict(ram_total_mib=32768.0, ram_used_mib=27648.0,
                                  ram_available_mib=5120.0, commit_used_mib=28672.0,
                                  commit_limit_mib=49152.0))

  def test_pdh_64_bit_values_and_invalid_status(self):
    names = [ctypes.create_unicode_buffer(name) for name in ('valid','invalid','zero')]
    data = (memory._CounterItem*3)()
    for i, name in enumerate(names):
      data[i].name = ctypes.cast(name, ctypes.c_wchar_p)
    data[0].value.value = 5*1024**3
    data[1].value.status = 0xC0000BC6
    data[1].value.value = 1
    data[2].value.status = 1

    def get_array(counter, fmt, size, count, buf):
      self.assertEqual(fmt, 0x9400)
      ctypes.cast(size, ctypes.POINTER(memory.DWORD)).contents.value = ctypes.sizeof(data)
      ctypes.cast(count, ctypes.POINTER(memory.DWORD)).contents.value = len(data)
      if buf is None:
        return 0x800007D2
      ctypes.memmove(buf, data, ctypes.sizeof(data))
      return 0

    self.assertEqual(memory._counter_values(get_array, memory.HANDLE(1)),
                     {'valid': 5120.0, 'zero': 0.0})

  def test_pdh_keeps_adapters_separate_and_closes_query(self):
    pdh = Mock()
    pdh.PdhOpenQueryW.return_value = 0
    pdh.PdhAddEnglishCounterW.return_value = 0
    pdh.PdhCollectQueryData.return_value = 0
    pdh.PdhCloseQuery.return_value = 0
    with patch.object(ctypes, 'WinDLL', return_value=pdh, create=True), \
         patch.object(memory, '_counter_values', side_effect=[
           {'gpu_a':1800.0,'gpu_b':1024.0}, {'gpu_a':240.0,'gpu_b':512.0}
         ]):
      result = memory._gpu_adapter_memory()
    self.assertEqual(result['adapters'], {
      'gpu_a':dict(dedicated_used_mib=1800.0,shared_used_mib=240.0),
      'gpu_b':dict(dedicated_used_mib=1024.0,shared_used_mib=512.0)
    })
    self.assertFalse(result['errors'])
    pdh.PdhCloseQuery.assert_called_once()

  def test_pdh_partial_failure_is_not_reported_as_zero(self):
    pdh = Mock()
    pdh.PdhOpenQueryW.return_value = 0
    pdh.PdhAddEnglishCounterW.return_value = 0
    pdh.PdhCollectQueryData.return_value = 0
    pdh.PdhCloseQuery.return_value = 0
    with patch.object(ctypes, 'WinDLL', return_value=pdh, create=True), \
         patch.object(memory, '_counter_values', side_effect=[{'gpu_a':1800.0},OSError('missing')]):
      result = memory._gpu_adapter_memory()
    self.assertEqual(result['adapters'], {'gpu_a':{'dedicated_used_mib':1800.0}})
    self.assertEqual(result['errors'], {'shared_used_mib':'missing'})
    pdh.PdhCloseQuery.assert_called_once()

  def test_pdh_collection_error_closes_query(self):
    pdh = Mock()
    pdh.PdhOpenQueryW.return_value = 0
    pdh.PdhAddEnglishCounterW.return_value = 0
    pdh.PdhCollectQueryData.return_value = 0xC0000BC6
    pdh.PdhCloseQuery.return_value = 0
    with patch.object(ctypes, 'WinDLL', return_value=pdh, create=True):
      with self.assertRaisesRegex(OSError, 'C0000BC6'):
        memory._gpu_adapter_memory()
    pdh.PdhCloseQuery.assert_called_once()

  def test_nvml_reports_capacity_and_releases_library(self):
    nvml = Mock()
    nvml.nvmlDeviceGetCount.return_value = 1
    nvml.nvmlDeviceGetName.return_value = b'GTX 1050 Ti'
    nvml.nvmlDeviceGetMemoryInfo.return_value = SimpleNamespace(
      total=4096*memory.MIB,used=3000*memory.MIB,free=1096*memory.MIB)
    with patch.dict(sys.modules, {'pynvml':nvml}):
      result = memory._nvidia_memory()
    self.assertEqual(result, [dict(index=0,name='GTX 1050 Ti',total_mib=4096.0,
                                   used_mib=3000.0,free_mib=1096.0)])
    nvml.nvmlShutdown.assert_called_once()

  def test_nvml_device_failure_still_releases_library(self):
    nvml = Mock()
    nvml.nvmlDeviceGetCount.return_value = 1
    nvml.nvmlDeviceGetHandleByIndex.side_effect = RuntimeError('GPU unavailable')
    with patch.dict(sys.modules, {'pynvml':nvml}):
      self.assertEqual(memory._nvidia_memory(),[dict(index=0,error='GPU unavailable')])
    nvml.nvmlShutdown.assert_called_once()

  def test_failed_probe_does_not_lose_other_readings(self):
    with patch.object(memory, '_system_memory', return_value={'ram_total_mib':32768}), \
         patch.object(memory, '_gpu_adapter_memory', side_effect=OSError('no counters')), \
         patch.object(memory, '_nvidia_memory', side_effect=ImportError('no NVML')):
      result = memory.memory_snapshot()
    self.assertEqual(result['system']['ram_total_mib'],32768)
    self.assertIn('no counters',result['errors']['windows_gpu'])
    self.assertIn('no NVML',result['errors']['nvidia_gpu'])
    self.assertGreaterEqual(result['sample_ms'],0)
    json.dumps(result)


if __name__ == '__main__':
  unittest.main()
