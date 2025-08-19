# PyInstaller hook for utils.scraper module
from PyInstaller.utils.hooks import collect_all, collect_submodules

# Collect all submodules
hiddenimports = collect_submodules('requests')
hiddenimports.extend(collect_submodules('urllib3'))
hiddenimports.extend(['charset_normalizer', 'idna', 'certifi'])

# Add project-specific modules
hiddenimports.extend([
    'utils.memory',
    'utils.network',
    'utils.progress',
    'utils.error_handling',
    'persistence.checkpoint',
    'img_scraper'
])

# Collect data files
datas = collect_all('requests')[1]
datas.extend(collect_all('urllib3')[1])
datas.extend(collect_all('certifi')[1])