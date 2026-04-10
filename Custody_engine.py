{\rtf1\ansi\ansicpg1252\cocoartf2868
\cocoatextscaling0\cocoaplatform0{\fonttbl\f0\fswiss\fcharset0 Helvetica;}
{\colortbl;\red255\green255\blue255;}
{\*\expandedcolortbl;;}
\margl1440\margr1440\vieww11520\viewh8400\viewkind0
\pard\tx720\tx1440\tx2160\tx2880\tx3600\tx4320\tx5040\tx5760\tx6480\tx7200\tx7920\tx8640\pardirnatural\partightenfactor0

\f0\fs24 \cf0 import hashlib\
import json\
import os\
from datetime import datetime, timezone\
from uuid import uuid4\
from pathlib import Path\
\
# custody_engine.py\
# exhibit labeling + chain-of-custody logging + integrity checks\
# for special ops evidence pipeline\
# dont refactor the chain list into a DB table without talking to legal first\
# they want the raw append-only log exportable as JSON for court submissions\
# trust me i already tried \'97 S.M. (Apr 2024)\
\
\
VALID_ACTIONS = ('RETRIEVED', 'TRANSFERRED', 'CHECKED_IN', 'CHECKED_OUT', 'SEALED', 'DUPLICATED')\
\
# evidence room locations \'97 hardcoded bc they basically never change\
# updated last time they moved the annex up to 3rd floor\
STORAGE_LOCATIONS = \{\
    'PRIMARY':   'Evidence Room A \'97 350 Jay St, Floor 2',\
    'ANNEX':     'Evidence Room B \'97 350 Jay St, Floor 3',\
    'DIGITAL':   'Secure Digital Vault \'97 KCDA-NAS-01',\
    'OFFSITE':   'Iron Mountain Facility #BK-0447',\
    'FIELD':     'Field Operations \'97 Location Varies',\
\}\
\
\
def _sha256(file_path):\
    """hash in chunks so we dont blow up memory on big surveillance dumps"""\
    h = hashlib.sha256()\
    try:\
        with open(file_path, 'rb') as f:\
            while True:\
                chunk = f.read(8192)\
                if not chunk:\
                    break\
                h.update(chunk)\
    except FileNotFoundError:\
        # happens way more than it should \'97 usually a bad mount on the NAS\
        raise FileNotFoundError(f"evidence file missing or inaccessible: \{file_path\}")\
    return h.hexdigest()\
\
\
def _generate_exhibit_id(case_id):\
    """\
    format: KCDA-\{case_id\}-EX-\{sequence\}\
    sequence part is just a truncated uuid, good enough for uniqueness\
    legal liked this format when we showed them so were stuck with it now\
    """\
    short_uid = uuid4().hex[:8].upper()\
    return f"KCDA-\{case_id\}-EX-\{short_uid\}"\
\
\
class CustodyChainError(Exception):\
    """raised when somebody tries something sketchy with the chain"""\
    pass\
\
\
class ExhibitLabel:\
    """\
    core object for tracking a single piece of evidence thru its lifecycle.\
\
    every action appended to self.chain is immutable once written \'97 we enforce\
    this at the app layer since were not using a real blockchain\
    (legal vetoed that idea, prob for the best honestly)\
\
    usage:\
        label = ExhibitLabel('2024-BK-09831', retrieval_data)\
        label.transfer('Det. Ramirez', 'Det. Okafor', reason='lab analysis')\
        label.check_in('DIGITAL')\
        label.seal(authorized_by='ADA Williams')\
    """\
\
    def __init__(self, case_id, retrieval_data, notes=None):\
        if not case_id or not retrieval_data.get('retrieved_by'):\
            raise CustodyChainError("case_id and retrieved_by are non-negotiable")\
\
        self.exhibit_id  = _generate_exhibit_id(case_id)\
        self.case_id     = case_id\
        self.created_at  = datetime.now(timezone.utc).isoformat()\
        self.handler     = retrieval_data['retrieved_by']\
        self.location    = retrieval_data.get('source_address', 'UNKNOWN')\
        self.file_path   = retrieval_data.get('file_path')\
        self.description = retrieval_data.get('description', '')\
        self.evidence_type = retrieval_data.get('evidence_type', 'DIGITAL')  # DIGITAL | PHYSICAL\
        self.is_sealed   = False\
        self._chain_hash = None  # running hash of the chain itself\
\
        # compute file hash if we got a path\
        # physical evidence obviously wont have one\
        if self.file_path and os.path.exists(self.file_path):\
            self.file_hash = _sha256(self.file_path)\
            self.file_size = os.path.getsize(self.file_path)\
        else:\
            self.file_hash = None\
            self.file_size = None\
\
        # the chain \'97 append only, period.\
        self.chain = []\
        self._append_event(\{\
            'action':   'RETRIEVED',\
            'by':       self.handler,\
            'location': self.location,\
            'hash':     self.file_hash,\
            'notes':    notes or f"Initial retrieval from \{self.location\}",\
        \})\
\
    def _append_event(self, event_data):\
        """everything goes thru here so we can enforce running hash + timestamps"""\
        if self.is_sealed:\
            raise CustodyChainError(\
                f"exhibit \{self.exhibit_id\} is sealed \'97 no modifications allowed. "\
                f"talk to the ADA if you need to unseal."\
            )\
\
        event_data['at'] = datetime.now(timezone.utc).isoformat()\
        event_data['seq'] = len(self.chain)\
\
        # running integrity hash \'97 each event includes hash of the prev one\
        # so if someone edits an old entry the whole thing breaks downstream\
        prev_hash = self._chain_hash or '0' * 64\
        event_str = json.dumps(event_data, sort_keys=True) + prev_hash\
        self._chain_hash = hashlib.sha256(event_str.encode()).hexdigest()\
        event_data['chain_hash'] = self._chain_hash\
\
        self.chain.append(event_data)\
\
    def transfer(self, from_handler, to_handler, reason=None, witness=None):\
        """\
        transfer custody between two people.\
        both names required \'97 we had an incident where someone only logged\
        the recipient and it turned into a 2hr argument in court about\
        who actually handed it off. never again\
        """\
        if from_handler != self.handler:\
            raise CustodyChainError(\
                f"chain of custody violation: \{from_handler\} is not current handler. "\
                f"current handler is \{self.handler\}"\
            )\
\
        event = \{\
            'action': 'TRANSFERRED',\
            'from':   from_handler,\
            'to':     to_handler,\
            'reason': reason or 'standard transfer',\
        \}\
        if witness:\
            event['witness'] = witness\
\
        self._append_event(event)\
        self.handler = to_handler\
\
    def check_in(self, storage_key, shelf_id=None):\
        """log evidence going into storage"""\
        if storage_key not in STORAGE_LOCATIONS:\
            raise CustodyChainError(\
                f"unknown storage location '\{storage_key\}'. "\
                f"valid options: \{', '.join(STORAGE_LOCATIONS.keys())\}"\
            )\
\
        self._append_event(\{\
            'action':   'CHECKED_IN',\
            'by':       self.handler,\
            'location': STORAGE_LOCATIONS[storage_key],\
            'shelf_id': shelf_id,  # physical shelf \'97 None for digital\
        \})\
        self.location = STORAGE_LOCATIONS[storage_key]\
\
    def check_out(self, handler, purpose):\
        """pull evidence from storage \'97 purpose is mandatory, no blank pulls"""\
        if not purpose:\
            raise CustodyChainError("you gotta say WHY youre pulling evidence. no blank purposes.")\
\
        self._append_event(\{\
            'action':  'CHECKED_OUT',\
            'by':      handler,\
            'from':    self.location,\
            'purpose': purpose,\
        \})\
        self.handler = handler\
\
    def duplicate(self, new_file_path, duplicated_by, reason='working copy'):\
        """\
        for when defense needs a copy or lab needs one for analysis.\
        dupe gets its own hash but stays linked to this exhibit id\
        """\
        if not os.path.exists(new_file_path):\
            raise CustodyChainError(f"duplicate file not found at \{new_file_path\}")\
\
        dup_hash = _sha256(new_file_path)\
        self._append_event(\{\
            'action':        'DUPLICATED',\
            'by':            duplicated_by,\
            'original_hash': self.file_hash,\
            'copy_hash':     dup_hash,\
            'copy_path':     str(new_file_path),\
            'reason':        reason,\
        \})\
        return dup_hash\
\
    def seal(self, authorized_by):\
        """\
        sealing is permanent within this session.\
        once sealed nothing else gets appended. only an ADA or supervisor\
        should be calling this \'97 if you're not one of those ppl dont touch it\
        """\
        self._append_event(\{\
            'action':        'SEALED',\
            'by':            self.handler,\
            'authorized_by': authorized_by,\
            'final_hash':    self.file_hash,\
            'chain_length':  len(self.chain),  # +1 bc of this event\
        \})\
        self.is_sealed = True\
\
    def verify_integrity(self):\
        """\
        replays the whole chain and recomputes hashes to check for tampering.\
        we run this automatically before any court submission \'97\
        if it fails the exhibit gets flagged and nobody has a good day\
        """\
        results = \{\
            'exhibit_id': self.exhibit_id,\
            'chain_valid': True,\
            'file_valid': None,\
            'errors': [],\
        \}\
\
        # walk thru chain and recompute every hash\
        running_hash = '0' * 64\
        for i, event in enumerate(self.chain):\
            expected_seq = i\
            if event.get('seq') != expected_seq:\
                results['chain_valid'] = False\
                results['errors'].append(f"sequence gap at position \{i\}")\
\
            check_event = \{k: v for k, v in event.items() if k != 'chain_hash'\}\
            event_str = json.dumps(check_event, sort_keys=True) + running_hash\
            computed = hashlib.sha256(event_str.encode()).hexdigest()\
\
            if computed != event.get('chain_hash'):\
                results['chain_valid'] = False\
                results['errors'].append(f"hash mismatch at seq \{i\} \'97 possible tampering")\
\
            running_hash = event.get('chain_hash', computed)\
\
        # check if actual file has been modified since we first grabbed it\
        if self.file_path and os.path.exists(self.file_path):\
            current_hash = _sha256(self.file_path)\
            results['file_valid'] = (current_hash == self.file_hash)\
            if not results['file_valid']:\
                results['errors'].append(\
                    f"file hash changed \'97 original: \{self.file_hash[:16]\}... "\
                    f"current: \{current_hash[:16]\}..."\
                )\
        elif self.evidence_type == 'PHYSICAL':\
            results['file_valid'] = None  # doesnt apply\
        else:\
            results['file_valid'] = False\
            results['errors'].append("evidence file missing from expected path")\
\
        return results\
\
    def export_chain(self, output_path=None):\
        """\
        dumps full chain as JSON for court or archival.\
        legal wants standalone files they can hand directly to defense counsel\
        """\
        payload = \{\
            'exhibit_id':    self.exhibit_id,\
            'case_id':       self.case_id,\
            'description':   self.description,\
            'evidence_type': self.evidence_type,\
            'created_at':    self.created_at,\
            'file_hash':     self.file_hash,\
            'is_sealed':     self.is_sealed,\
            'chain':         self.chain,\
            'exported_at':   datetime.now(timezone.utc).isoformat(),\
            'total_events':  len(self.chain),\
        \}\
\
        if output_path:\
            out = Path(output_path)\
            out.parent.mkdir(parents=True, exist_ok=True)\
            with open(out, 'w') as f:\
                json.dump(payload, f, indent=2)\
\
        return payload\
\
    def summary(self):\
        """quick printout for the terminal \'97 mostly use this during intake shifts"""\
        handlers = []\
        for e in self.chain:\
            if e.get('to'):\
                handlers.append(e['to'])\
        unique_handlers = list(dict.fromkeys([self.chain[0].get('by', '?')] + handlers))\
\
        return (\
            f"[\{self.exhibit_id\}] \{self.description or 'No description'\}\\n"\
            f"  Case:     \{self.case_id\}\\n"\
            f"  Type:     \{self.evidence_type\}\\n"\
            f"  Handler:  \{self.handler\}\\n"\
            f"  Location: \{self.location\}\\n"\
            f"  Events:   \{len(self.chain)\}\\n"\
            f"  Chain:    \{' \uc0\u8594  '.join(unique_handlers)\}\\n"\
            f"  Sealed:   \{'YES' if self.is_sealed else 'no'\}\\n"\
            f"  Hash:     \{(self.file_hash or 'N/A')[:24]\}..."\
        )\
\
    def __repr__(self):\
        return f"<ExhibitLabel \{self.exhibit_id\} | \{self.handler\} | events=\{len(self.chain)\}>"}