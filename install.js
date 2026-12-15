module.exports = {
  run: [
    {
      when: "{{exists('.cache/wheels')}}",
      method: "shell.run",
      params: {
        bluefairy: "off",
        message: [
          "uv venv .venv --python 3.15 --allow-existing",
          "uv pip install --python .venv\\Scripts\\python.exe --no-index --find-links .cache\\wheels --require-hashes -r registry\\python-runtime-requirements.txt"
        ]
      }
    },
    {
      when: "{{!exists('.cache/wheels')}}",
      method: "shell.run",
      params: {
        bluefairy: "off",
        message: [
          "uv venv .venv --python 3.15 --allow-existing",
          "uv pip install --python .venv\\Scripts\\python.exe --require-hashes -r registry\\python-runtime-requirements.txt"
        ]
      }
    },
    {
      method: "shell.run",
      params: {
        path: "apps/desktop",
        bluefairy: "off",
        message: [
          "npm ci",
          "npm run build"
        ]
      }
    }
  ]
}
