"""Generic case scope, exact media identity and isolated application acceptance."""
import copy
from datetime import date,timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
from media_link_cases import load_case,check_result


def binding(tmdb='81',season=5,start=7):
    return dict(kind='season',tmdb_id=tmdb,season_number=season,episode_start=start,episode_end=start+1)


class CaseTests(unittest.TestCase):
    def case(self):
        return dict(case_id='arbitrary-two-series',subjects=[dict(subject_id=203001,expect='match',bindings=[binding()])])

    def load(self,data):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'case.json';p.write_text(json.dumps(data));return load_case(p)

    def test_exact_identity_and_invalid_scope_rejected(self):
        case=self.case();self.assertEqual(self.load(case),case)
        variants=[]
        for key,value in [('case_id','../private'),('subjects',[]),('subjects',case['subjects']*2)]:
            variants.append(dict(case,**{key:value}))
        variants.append(dict(case,token='forbidden'))
        for key,value in [('subject_id',True),('subject_id',0),('expect','execute'),('bindings',[]),('bindings',[dict(binding(),season_number=0)]),('bindings',[dict(binding(),tmdb_id='not-an-id')]),('bindings',[dict(binding(),episode_start=9,episode_end=8)])]:
            variants.append(dict(case,subjects=[dict(case['subjects'][0],**{key:value})]))
        for value in variants:
            with self.subTest(value=value),self.assertRaises(ValueError):self.load(value)
        self.assertTrue(self.load(dict(case,subjects=[dict(subject_id=3,expect='preserve')])) )

    def test_match_checks_tmdb_and_kind_and_preserve_checks_full_saved_record(self):
        row=self.case()['subjects'][0];full=dict(binding(),id='original',emby_item_id='season')
        self.assertTrue(check_result(row,[],[full]))
        self.assertFalse(check_result(row,[],[dict(full,tmdb_id='999')]))
        self.assertFalse(check_result(row,[],[dict(full,kind='movie')]))
        preserve=dict(subject_id=1,expect='preserve')
        self.assertFalse(check_result(preserve,[full],[dict(full,emby_item_id='changed')]))
        self.assertTrue(check_result(preserve,[full],[full]))

    def test_duplicate_json_keys_are_not_silently_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'case.json';p.write_text('{"case_id":"a","case_id":"b","subjects":[]}')
            with self.assertRaises(ValueError):load_case(p)

    def test_unrelated_franchises_and_different_ordinals_run_real_matcher_in_copy(self):
        from verify_media_links_readonly import run_case
        from app.services.portability import import_document,export_database
        import httpx
        from app.providers.emby import Emby
        from app.providers.bangumi import Bangumi
        cases=[(203001,'星海航路 第二季','星海航路','81',5,7,101,date(2020,1,1)),
            (203002,'図書館 3rd Season','図書館','92',9,21,50,date(2021,2,1))]
        document=json.loads((ROOT/'docs/contracts/export-v1.example.json').read_text())
        for sid,name,base,tmdb,season,start,sort,first in cases:
            w=copy.deepcopy(document['works'][0]);w.update(id=str(uuid4()),bangumi_subject_id=sid,bindings=[])
            w['metadata'].update(name=name,name_cn=name,air_date=str(first));document['works'].append(w)
        spec=dict(case_id='two-unrelated-families',subjects=[dict(subject_id=sid,expect='match',bindings=[binding(tmdb,season,start)]) for sid,name,base,tmdb,season,start,sort,first in cases])
        def providers():
            rows=[]
            for sid,name,base,tmdb,season,start,sort,first in cases:
                rows += [dict(Id=f'series{sid}',Type='Series',Name=base,ProviderIds={'Tmdb':tmdb}),
                    dict(Id=f'season{sid}',Type='Season',Name='任意季名',SeriesId=f'series{sid}',IndexNumber=season)]
                rows += [dict(Id=f'ep{sid}-{i}',Type='Episode',Name='合成集',SeasonId=f'season{sid}',ParentIndexNumber=season,
                    IndexNumber=start+i,PremiereDate=str(first+timedelta(days=i*7)),LocationType='FileSystem') for i in range(2)]
            def media(request):
                self.assertEqual(request.method,'GET');p=request.url.params
                if request.url.path.endswith('/System/Info'):return httpx.Response(200,json={'Id':'synthetic-emby-server'})
                if request.url.path.endswith('/Library/MediaFolders'):return httpx.Response(200,json={'Items':[{'Id':'lib'}],'TotalRecordCount':1})
                self.assertTrue(request.url.path.endswith('/Items'));self.assertNotIn('SearchTerm',p)
                kinds=p.get('IncludeItemTypes','').split(',')
                found=[r for r in rows if r['Type'] in kinds]
                if kinds==['Season']:found=[r for r in found if r.get('SeriesId')==p['ParentId']]
                if kinds==['Episode']:found=[r for r in found if r.get('SeasonId')==p['ParentId']]
                return httpx.Response(200,json={'Items':found,'TotalRecordCount':len(found)})
            def metadata(request):
                self.assertEqual(request.method,'GET');self.assertNotIn('Authorization',request.headers)
                sid=int(request.url.params['subject_id']) if request.url.path=='/v0/episodes' else int(request.url.path.rsplit('/',1)[1])
                sid,name,base,tmdb,season,start,sort,first=next(c for c in cases if c[0]==sid)
                if request.url.path!='/v0/episodes':return httpx.Response(200,json={'id':sid,'type':2,'name':name,'name_cn':name,'date':str(first),'platform':'TV'})
                return httpx.Response(200,json={'total':2,'limit':100,'offset':0,'data':[
                    dict(id=sid*10+i,subject_id=sid,type=0,sort=sort+i,name='合成章节',airdate=str(first+timedelta(days=i*7))) for i in range(2)]})
            return Emby('http://fixture.invalid','synthetic',transport=httpx.MockTransport(media)),Bangumi('synthetic','fixture/AniTrace/0.3',transport=httpx.MockTransport(metadata))
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'source.sqlite3';import_document(document,source)
            before=export_database(source)
            e,b=providers();first=run_case(spec,source,emby=e,bgm=b)
            self.assertTrue(first['passed']);self.assertEqual(first['newly_linked'],2)
            self.assertTrue(all(r['matching_exercised'] for r in first['outcomes']))
            self.assertEqual(export_database(source)['works'],before['works'])
            seeded=copy.deepcopy(before)
            for w in seeded['works']:
                if w['bangumi_subject_id'] in (203001,203002):
                    expected=next(r['bindings'][0] for r in spec['subjects'] if r['subject_id']==w['bangumi_subject_id'])
                    w['bindings']=[dict(expected,id=str(uuid4()),emby_server_id='synthetic-emby-server',emby_item_id=f"season{w['bangumi_subject_id']}",confirmed_at='2026-10-30T00:00:00Z')]
            second_source=Path(tmp)/'bound.sqlite3';import_document(seeded,second_source)
            e,b=providers();cached=run_case(spec,second_source,emby=e,bgm=b)
            self.assertTrue(cached['passed']);self.assertFalse(any(r['matching_exercised'] for r in cached['outcomes']))
            original=export_database(second_source)
            e,b=providers();again=run_case(spec,second_source,recompute=True,emby=e,bgm=b)
            self.assertTrue(again['passed']);self.assertEqual(again['newly_linked'],2)
            self.assertEqual(set(again['temporary_reset_subjects']),{203001,203002})
            self.assertEqual(export_database(second_source)['works'],original['works'])
            self.assertEqual(again['remote_writes'],0)
