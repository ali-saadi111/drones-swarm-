from setuptools import setup

package_name = 'swarmsim_autonomy'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='swarmsim',
    maintainer_email='swarmsim@example.com',
    description='reference on-board autonomy (drone-local only): agent, mapper, beacon',
    license='BSD-3-Clause',
    entry_points={'console_scripts': ['beacon = swarmsim_autonomy.beacon:main',
                                      'bad_peeker = swarmsim_autonomy.bad_peeker:main',
                                      'agent = swarmsim_autonomy.agent:main',
                                      'mapper = swarmsim_autonomy.mapper:main']},
)
