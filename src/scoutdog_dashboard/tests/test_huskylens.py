import struct
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sensors import HuskyLens, packet, decode_detections

class Bus:
    def __init__(self, data): self.data = iter(data); self.writes = []
    def read_byte(self, address): return next(self.data)
    def write_i2c_block_data(self, address, register, data): self.writes.append((address, register, bytes(data)))

class HuskyTests(unittest.TestCase):
    def test_mode_packet_matches_protocol(self):
        self.assertEqual(packet(0x2d, b'\x05\x00'), bytes.fromhex('55aa11022d050044'))
    def test_mode_needs_ack_and_clears_old_results(self):
        h=HuskyLens(enabled=False); h.halt.wait=Mock()
        h.reading['blocks']=[{'id': 2}]
        bus=Bus(packet(0x2e)); h._switch(bus,'tag_recognition')
        self.assertEqual(h.mode,'tag_recognition')
        self.assertEqual(h.mode_generation,1)
        self.assertEqual(h.sample_generation,-1)
        self.assertEqual(h.reading['blocks'],[])
        self.assertEqual(bus.writes[0][2],packet(0x2d,b'\x05\x00'))
    def test_wrong_ack_does_not_claim_success(self):
        h=HuskyLens(enabled=False); h.halt.wait=Mock()
        with self.assertRaises(ValueError): h._switch(Bus(packet(0x29)), 'face_recognition')
        self.assertIsNone(h.mode)
    def test_no_unknown_or_overlapping_modes(self):
        h=HuskyLens(enabled=False)
        with self.assertRaises(ValueError): h.set_mode('delete_learned_targets')
        h.enabled=True; h.switching=True
        with self.assertRaises(RuntimeError): h.set_mode('tag_recognition')
    def test_line_arrows_are_decoded(self):
        data=packet(0x29,struct.pack('<HHH',2,1,22))
        data+=packet(0x2a,struct.pack('<HHHHH',160,120,40,30,1))
        data+=packet(0x2b,struct.pack('<HHHHH',140,230,170,50,2))
        result=decode_detections(Bus(data),float('inf'))
        self.assertEqual(result['blocks'][0]['id'],1)
        self.assertEqual(result['arrows'][0]['x_head'],170)
        self.assertEqual(result['frame'],22)
    def test_bad_geometry_is_rejected(self):
        data=packet(0x29,struct.pack('<HHH',1,0,0))+packet(0x2b,struct.pack('<HHHHH',500,10,20,30,0))
        with self.assertRaises(ValueError): decode_detections(Bus(data),float('inf'))
    def test_real_person_box_can_extend_past_frame_edge(self):
        data=packet(0x29,struct.pack('<HHH',1,1,25))+packet(0x2a,struct.pack('<HHHHH',113,130,121,262,1))
        result=decode_detections(Bus(data),float('inf'))
        self.assertEqual(result['blocks'][0],{'x':113,'y':130,'width':121,'height':262,'id':1})
    def test_malformed_block_center_and_unbounded_sizes_are_rejected(self):
        for geometry in [(321,130,121,262),(113,241,121,262),(113,130,0,262),(113,130,641,262),(113,130,121,481)]:
            data=packet(0x29,struct.pack('<HHH',1,1,25))+packet(0x2a,struct.pack('<HHHHH',*geometry,1))
            with self.subTest(geometry=geometry), self.assertRaises(ValueError):
                decode_detections(Bus(data),float('inf'))
    def test_confirmed_labels_are_scoped_to_mode_without_mutating_measurement(self):
        import time
        h=HuskyLens(enabled=False);h.labels={'object_recognition':{1:'person'}}
        h.reading.update(connected=True,blocks=[{'id':1}]);h.sample_at=time.monotonic()
        h.mode='object_recognition'
        self.assertEqual(h.status()['blocks'][0]['label'],'person')
        self.assertNotIn('label',h.reading['blocks'][0])
        h.mode='face_recognition'
        self.assertNotIn('label',h.status()['blocks'][0])

if __name__ == '__main__': unittest.main()
