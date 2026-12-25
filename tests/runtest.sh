#! /bin/bash
# Needs Linux, root, cmake, gcc, g++, libseccomp-dev and Python 3. Installs to /usr/lib/judger.
set -ex
dir=$(cd "$(dirname "$0")" && pwd)
python3 -V
gcc -v
g++ -v

cd "$dir/.."
rm -rf build && mkdir build && cd build && cmake ..
make
make install
# the binding does not have to be installed
cd "$dir/Python_and_core" && PYTHONPATH="$dir/../bindings/Python" python3 test.py
