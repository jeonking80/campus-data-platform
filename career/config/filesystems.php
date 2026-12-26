<?php

// 파일을 주고받는 기능이 없으므로 저장소를 여는 기본 주소(/storage)를 만들지 않는다
return ['disks' => ['local' => ['driver' => 'local', 'root' => storage_path('app')]]];
