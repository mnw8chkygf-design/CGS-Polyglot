$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
$python = Join-Path $projectRoot '.runtime-venv\Scripts\python.exe'
$cmake = Join-Path $projectRoot '.runtime-venv\Scripts\cmake.exe'
if (-not (Test-Path -LiteralPath $cmake)) { & $python -m pip install cmake==4.1.3 }
if (-not (Test-Path -LiteralPath 'tools\CTranslate2\CMakeLists.txt')) {
    git clone --depth 1 --branch v4.6.0 https://github.com/OpenNMT/CTranslate2.git tools/CTranslate2
    if ($LASTEXITCODE -ne 0) { throw 'CTranslate2 clone failed' }
}
git -C tools/CTranslate2 submodule update --init --depth 1 third_party/spdlog third_party/cpu_features third_party/ruy
if ($LASTEXITCODE -ne 0) { throw 'CTranslate2 submodules failed' }
git -C tools/CTranslate2/third_party/ruy submodule update --init --depth 1 third_party/cpuinfo
if ($LASTEXITCODE -ne 0) { throw 'Ruy submodules failed' }
& $cmake -S tools/CTranslate2 -B tools/CTranslate2/build-cpu -G 'Visual Studio 17 2022' -A x64 -DWITH_MKL=OFF -DWITH_RUY=ON -DWITH_CUDA=OFF -DWITH_CUDNN=OFF -DBUILD_CLI=OFF -DBUILD_TESTS=OFF -DOPENMP_RUNTIME=NONE '-DCMAKE_CXX_FLAGS=/utf-8' '-DCMAKE_POLICY_VERSION_MINIMUM=3.5'
if ($LASTEXITCODE -ne 0) { throw 'CMake configure failed' }
& $cmake --build tools/CTranslate2/build-cpu --config Release --parallel 6
if ($LASTEXITCODE -ne 0) { throw 'CTranslate2 CPU build failed' }
