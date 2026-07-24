#Zeinab El-Rewini
#University of Waterloo
#04/06/21

import os
import argparse
import glob
import subprocess
import re
import shutil 
import time
import traceback
import sys
import hashlib
import logging
import csv
from pathlib import Path
from itertools import chain
import random
import getpass
# from datetime import datetime
from android10decompilation import *
from android9decompilation import *
from android8decompilation import *

def copyFromMounted(topLevelDir):
	print("\n ** Copying relevant files from mounted image **")

	subprocess.call("mkdir -p AllFiles/framework", shell=True)   
	subprocess.call("mkdir -p AllFiles/app", shell=True)   

	subprocess.call("cp -r ./mountedImage/" + topLevelDir + "framework/* ./AllFiles/framework", shell=True)
	subprocess.call("cp -r ./mountedImage/" + topLevelDir + "app/* ./AllFiles/app", shell=True)
	subprocess.call("cp -r ./mountedImage/" + topLevelDir + "priv-app/* ./AllFiles/app", shell=True)

	if(os.path.isdir("mountedImage/" + topLevelDir + "data-app")):
		subprocess.call("cp -r ./mountedImage/" + topLevelDir + "data-app/* ./AllFiles/app", shell=True)


########################################
#Create final & working folders.  
########################################
def makeFinalAndWorking(topLevelDir):        
	print("\n ** Creating final & working directories **")

	subprocess.call("mkdir -p final/framework", shell=True)
	subprocess.call("mkdir -p final/app", shell=True)
	subprocess.call("mkdir -p final/etc", shell=True)
	subprocess.call("mkdir -p working/framework", shell=True)
	subprocess.call("mkdir -p working/app", shell=True)

	subprocess.call("cp -r ./mountedImage/" + topLevelDir + "etc/* ./final/etc", shell=True)
	subprocess.call("cp ./mountedImage/" + topLevelDir + "build.prop ./final/", shell=True)


def mount(fileName, toolsDir):
	subprocess.call("mkdir -p mountedImage", shell=True)
	print("\n*Attempting to mount " + fileName + "*\n")
	filesystem = subprocess.check_output(("\"" + toolsDir + "/imjtool/imjtool.ELF64\" " + fileName), stderr=subprocess.STDOUT, shell=True)
	if("erofs" in (filesystem.decode("utf-8")).lower()):
		print("Hello - 1")
		subprocess.call("mount -t erofs -o loop " + fileName + " mountedImage", shell=True)
		subprocess.call("chmod -R 755 mountedImage", shell=True)
	elif("ext4" in (filesystem.decode("utf-8")).lower()):
		print("Hello - 2")
		subprocess.call("mount -t ext4 -o loop -rw " + fileName + " mountedImage", shell=True)
		subprocess.call("chmod -R 755 mountedImage", shell=True)
	elif("sparse" in (filesystem.decode("utf-8")).lower()):
		print("Hello - 3")
		subprocess.call("\"" + toolsDir + "/imjtool/imjtool.ELF64\" " + fileName + " extract", stderr=subprocess.STDOUT, shell=True)
		if(not os.path.isfile("./extracted/image.img")):
			print("Hello - 4")

			raise Exception("imjtool could not extract image.img")
		else:
			print("Hello - 5")

			newfilesystem = subprocess.check_output(("\"" + toolsDir + "/imjtool/imjtool.ELF64\" ./extracted/image.img"), stderr=subprocess.STDOUT, shell=True)
			print(newfilesystem.decode("utf-8").lower())
			if("erofs" in (newfilesystem.decode("utf-8")).lower()):
				print("Hello - 6")

				subprocess.call("mount -t erofs -o loop ./extracted/image.img mountedImage", shell=True)
			else:
				print("Hello - 7")

				subprocess.call("mount -o loop -rw ./extracted/image.img mountedImage", shell=True)
				subprocess.call("chmod -R 755 mountedImage", shell=True)
	else:
		print("Hello - 8")
		# quit()
		# subprocess.call("cp -r " + fileName + " mountedImage", shell = True)
		subprocess.call("mount -o loop -rw " + fileName + " mountedImage", shell=True)
		subprocess.call("chmod -R 755 mountedImage", shell=True)

def createOutputDirectory(romDir, vendor, vNum, romName, original_file ,file):
	#Step One: Check if another directory has the same name & change name if necessary
	if(os.path.isdir(romDir + "/ROMs/" + vendor + "/" + vNum[0] + "/" + romName)):

		#Find how many files start with the same name 
		romList = glob.glob(romDir + "/ROMs/" + vendor + "/" + vNum[0] + "/" + romName + "*/")
		romNumber = str(len(romList) + 1)

		romName = romName + "--" + romNumber

	#Step Two: Create new directory 
	subprocess.call("mkdir -p \"" + romDir + "/ROMs/" + vendor + "/" + vNum + "/" + romName + "/" + original_file +"\"", shell=True)
	
	#Step Three: Move final output directory to its propery subdirectory within ROMs
	subprocess.call("cp -r ./final/* \"" + romDir + "/ROMs/" + vendor + "/" + vNum + "/" + romName + "/" + original_file + "\"", shell=True)

	#Step Four: Set read/write permissions 
	subprocess.call("chmod -R g+rw \"" + romDir + "/ROMs/" + vendor + "/" + vNum + "/" + romName + "/" + original_file + "\"", shell=True)

	#Step Five: Move the zip file itself to another directory to indicate that a corresponding ROMs directory has been produced for this ROM. 
	subprocess.call("mv \"" + file + "\" "  + "\"" + romDir + "/ToUpload\"", shell=True)      


def main():

	########################################
	#Id-ing ROM & tools directories
	########################################
	argparser = argparse.ArgumentParser()
	argparser.add_argument("-r", help="path to roms", required=True)
	argparser.add_argument("-t", help="path to tools", required=True)

	args= argparser.parse_args()
	romDir = args.r
	toolsDir = args.t


	########################################
	#Setting directory with un-evaluated ROMs
	########################################
	directory = os.fsencode(romDir)
	os.chdir(directory)


	########################################
	#Making subdirectories for ROM organization 
	#Opening files with version/error info
	########################################
	errorLog = open("errorLog.txt", "w+")
	subprocess.call("mkdir -p ./ToUpload", shell=True)
	subprocess.call("mkdir -p ./Errors", shell=True)
	versionsLog = open("versions.txt", "w+")


	########################################
	#For each zip-file in the ROMs directory
	#Unzip & go to the unzipped File
	#Attempt to extract system.img & mount
	#If this works, then place in appropriate 
	#version sub-folder. 
	########################################
	zip_only_list = glob.glob(romDir + "/*zip")
	kdz_list = glob.glob(romDir + "/*kdz")
	rar_list = glob.glob(romDir + "/*rar")
	#tar_list = glob.glob(romDir + "/*tar.gz")
	zip_list = list(chain(zip_only_list, kdz_list, rar_list))

	for file in zip_list:
		os.chdir(directory)
		shortZipName = file.split("/")[-1]
		officialFirmwareFolder = ""

		try: 
			###################################
			#Extract system.image from kdz file 
			###################################
			if(file.endswith("kdz")):
				kdzName = kdz_list[0].split("/")[-1]
				subprocess.call("mkdir -p /home/temp", shell =True)
				subprocess.call("\"" + toolsDir + "\"/SALT/kdzmanager.sh -x \"" + kdzName+ "\" -d /home/temp", shell=True)

				image_list = list(chain(glob.glob("/home/temp/extracteddz/system*.image"), glob.glob("/home/temp/extracteddz/system*.img"), glob.glob("/home/temp/extracteddz/super*.image"), glob.glob("/home/temp/extracteddz/super*.img")))
				if(len(image_list) > 0):
					officialFirmwareFolder = "/home/temp/extracteddz"
					os.chdir(officialFirmwareFolder)
					subprocess.call("rename 's/\\.image$/.img/' *.image", shell =True)
					system_img_list = glob.glob("/home/temp/extracteddz/system*.img")
					super_img_list = glob.glob("/home/temp/extracteddz/super*.img")
					print(system_img_list)

					if(len(system_img_list) > 1):
						subprocess.call("cat system*img > system.img", shell =True)

					if(len(super_img_list) > 1):
						subprocess.call("cat super*img > super.img", shell =True)

					
			###################################
			#Unzip & go to proper subdirectory. 
			###################################
			else:
				subprocess.call("unar \"" + file + "\" -o /home/temp", shell=True)
				
			os.chdir("/home/temp")
			subDirectories = next(os.walk("."))[1]
			subFiles = next(os.walk("."))[2]
			if(len(subDirectories) == 1 and len(subFiles) == 0):
				os.chdir(subDirectories[0])
				

			#############################
			#Find possible paths 
			#to system.img.  
			#############################
			firmwareFolderPaths = list(Path(os.getcwd()).rglob('Firmware/'))
			romFolderPaths = list(Path(os.getcwd()).rglob('Rom*/'))
			currentFolderPaths = list(Path(os.getcwd()).rglob('.'))
			possibleFirmwareFolders =  set(chain(firmwareFolderPaths, romFolderPaths, currentFolderPaths))

			
			#############################
			#For each potential path, try 
			#to find/generate system.img.
			#############################
			for firmwareFolder in possibleFirmwareFolders:
				if(os.path.isdir(firmwareFolder)):
					os.chdir(firmwareFolder)
					
					###############################
					#See if there's a kdz file in 
					#a Firmware folder. 
					###############################
					if(not file.endswith("kdz")):
						kdz = glob.glob("*kdz")
						if(len(kdz) > 0):
							kdzName = kdz[0].split("/")[-1]
							subprocess.call("mkdir -p /home/temp", shell =True)
							subprocess.call("\"" + toolsDir + "\"/SALT/kdzmanager.sh -x \"" + kdzName+ "\" -d /home/temp", shell=True)

						image_list = list(chain(glob.glob("/home/temp/extracteddz/system*.image"), glob.glob("/home/temp/extracteddz/system*.img"), glob.glob("/home/temp/extracteddz/super*.image"), glob.glob("/home/temp/extracteddz/super*.img")))
						if(len(image_list) > 0):
							officialFirmwareFolder = "/home/temp/extracteddz"
							os.chdir(officialFirmwareFolder)
							subprocess.call("rename 's/\.image$/.img/' *.image", shell =True)
							break


					###############################
					#If we encounter a .pac file 
					###############################
					pac = glob.glob("*pac")
					if(len(pac) > 0):
						subprocess.call("\"" + toolsDir + "\"/pacextractor/pacextractor \"" + pac[0] + "\"", shell=True)


					###############################
					#See if there's an update.zip file in 
					#a Firmware folder. 
					###############################
					updatefiles = glob.glob("*/dload/update*.zip")
					for updatefile in updatefiles:
						if("preload" not in updatefile and "cust" not in updatefile):
							subprocess.call("unzip \"" + updatefile + "\" -d /home/temp/updatefile", shell=True)
							updateappfile = glob.glob("/home/temp/updatefile/UPDATE.APP")
							if(len(updateappfile) > 0):
								subprocess.call("\"" + toolsDir + "/splitupdata.pl/splitupdate\" /home/temp/updatefile/UPDATE.APP", shell=True)
								if(os.path.isfile(str(firmwareFolder) + "/output/SUPER.img")):
									subprocess.call("mv \"" + str(firmwareFolder) + "/output/SUPER.img\" /home/temp/updatefile/super.img", shell=True)
									subprocess.call("rm -r \"" + str(firmwareFolder) + "/output\"", shell=True)
									officialFirmwareFolder = "/home/temp/updatefile"
									os.chdir(officialFirmwareFolder)
									firmwareFolder = os.getcwd()
									break
								elif(os.path.isfile(str(firmwareFolder) + "/output/SYSTEM.img")):
									subprocess.call("mv \"" + str(firmwareFolder) + "/output/SYSTEM.img\" /home/temp/updatefile/system.img", shell=True)
									os.chdir("/home/temp/updatefile")
									firmwareFolder = os.getcwd()
									break

					###############################
					#See if there's an update.zip file in 
					#a Firmware folder. 
					###############################
					if(os.path.isfile("payload.bin")):
						subprocess.call("python3 \"" + toolsDir + "/payload_dumper/payload_dumper.py\" payload.bin --out \"" + str(firmwareFolder) + "\"", shell=True)
						if(os.path.isfile("system.img")):
							officialFirmwareFolder = str(firmwareFolder)
							break
							


					###############################
					#See if there's multiple unsparse 
					#super.img files that need to be combined.
					###############################
					sectorInfoXmlFiles = glob.glob(str(firmwareFolder) + "/*rawprogram*unsparse*xml")
					if(len(sectorInfoXmlFiles) == 0):
						sectorInfoXmlFiles = glob.glob(str(firmwareFolder) + "/*rawprogram0.xml")
					if(len(sectorInfoXmlFiles) == 0):
						sectorInfoXmlFiles = glob.glob(str(firmwareFolder) + "/*rawprogram*xml.bak")
					superImgFiles = glob.glob("*super*.img")
					if(len(superImgFiles) > 1 and len(sectorInfoXmlFiles) > 0):
						superImgFolderMatcher = re.search('(.*)rawprogram.*', sectorInfoXmlFiles[0]) 
						superImgFolder = superImgFolderMatcher.group(1)
						xmlFile = sectorInfoXmlFiles[0].split("/")[-1]

						if(superImgFolder is None):
							superImgFolder = ""	
						os.chdir(superImgFolder)
						subprocess.call("\"" + toolsDir + "/atcmd/extract/combine_unsparse.sh\" \"" + superImgFolder + "\" super " + xmlFile + " lenovo", shell=True)

						if(not os.path.isfile("super.img")):
							os.chdir(str(firmwareFolder))
					elif(len(superImgFiles) > 1):
						subprocess.call("cat super*img > super.img", shell =True)



					###############################
					#Attempt to generate system.img 
					#if not currently available. 
					###############################
					if(not (os.path.isfile("system.img") or os.path.isfile("system.img.ext4") or os.path.isfile("system.image") or os.path.isfile("super.img"))):
						apFile0 = [filename for filename in os.listdir(firmwareFolder) if ((filename.split("/")[-1]).endswith(".md5") and (filename.split("/")[-1]).startswith("A"))]
						apFile = [filename for filename in os.listdir(firmwareFolder) if ((filename.split("/")[-1]).endswith(".md5"))]
						
						if(apFile0): 
							for aFile in apFile0:
								print(aFile)
								subprocess.call("tar -x -v -f \"" + str(firmwareFolder) + "/" + aFile + "\"", shell=True)
								if(os.path.isfile("system.img") or os.path.isfile("system.img.ext4")):
									break
					   
						elif(apFile):
							for aFile in apFile:
								print(aFile)
								subprocess.call("tar -x -v -f \"" + str(firmwareFolder) + "/" + aFile + "\"", shell=True)
								if(os.path.isfile("system.img") or os.path.isfile("system.img.ext4")):
									break
					   
						if(os.path.isfile("system.img.lz4")):
							subprocess.call("\"" + toolsDir + "/lz4/lz4\" -d \"" + str(firmwareFolder) + "/system.img.lz4\"", shell=True)

						if(os.path.isfile("system.img.ext4.lz4")):
							subprocess.call("\"" + toolsDir + "/lz4/lz4\" -d \"" + str(firmwareFolder) + "/system.img.ext4.lz4\"", shell=True)
						


					###############################
					#See if there's a system.new.dat.br file  
					#a Firmware folder. 
					###############################
					if(os.path.isfile("system.new.dat.br")):
						subprocess.call("brotli -d system.new.dat.br", shell=True)


					###############################
					#See if there's a system.new.dat file  
					#a Firmware folder. 
					###############################
					# get all the dat files and convert them to img files
					systemNewDatFiles = [fn for fn in glob.glob("system.new.dat.*")]
					print("----------------------")
					print(systemNewDatFiles)
					if(os.path.isfile("system.new.dat") and os.path.isfile("system.transfer.list")):
						subprocess.call("python3 " + "\"" + toolsDir + "/sdat2img/sdat2img.py\" system.transfer.list system.new.dat", shell=True)
						


					###############################
					#See if there's a super.img file  
					#a Firmware folder. 
					###############################

					#***Augmentation***#
					#decompress .lz4 archive
					if(os.path.isfile("super.img.lz4")):
						print("Found super.img.lz4. Decompressing lz4 archive")
						# subprocess.call("\"" + toolsDir + "/lz4/lz4" + " -d super.img.lz4 super.img" , shell=True)
						# subprocess.call("\"" + toolsDir + "/lz4/lz4\" -d \"" + "/super.img.lz4", shell=True)
						subprocess.call("\"" + toolsDir + "/lz4/lz4\" super.img.lz4", shell=True)
						print("Decompressed: super.img.lz4 -> super.img")


					if(os.path.isfile("super.img")):
						print("Converting super.img to super.raw")
						filesystem = subprocess.check_output(("\"" + toolsDir + "/imjtool/imjtool.ELF64\" super.img"), stderr=subprocess.STDOUT, shell=True)
						if("sparse" in (filesystem.decode("utf-8")).lower()):
							subprocess.call("\"" + toolsDir + "\"/simg2img/simg2img super.img super.raw", stderr=subprocess.STDOUT, shell=True)
							print("Unpacking super.raw")
							subprocess.call("\"" + toolsDir + "\"/lpunpack_and_lpmake/bin/lpunpack super.raw", stderr=subprocess.STDOUT, shell=True)
						else:
							print("Unpacking super.img")
							subprocess.call("\"" + toolsDir + "\"/lpunpack_and_lpmake/bin/lpunpack super.img", stderr=subprocess.STDOUT, shell=True)

					###############################
					#See if there's multiple unsparse 
					#system.img files that need to be combined.
					###############################
					systemImgFiles = [fn for fn in glob.glob("*system*.img") if not os.path.basename(fn).endswith('other.img')]

					if(len(systemImgFiles) > 1 and len(sectorInfoXmlFiles) > 0):
						systemImgFolderMatcher = re.search('(.*)rawprogram.*', sectorInfoXmlFiles[0]) 
						systemImgFolder = systemImgFolderMatcher.group(1)
						if(systemImgFolder is None):
							systemImgFolder = ""
						xmlFile = sectorInfoXmlFiles[0].split("/")[-1]
						os.chdir(systemImgFolder)
						subprocess.call("\"" + toolsDir + "/atcmd/extract/combine_unsparse.sh\" \"" + systemImgFolder + "\" system " + xmlFile + " lenovo", shell=True)
						if(os.path.isfile("system.img")):
							officialFirmwareFolder = systemImgFolder
							break  
						else:
							os.chdir(str(firmwareFolder))
					elif(len(systemImgFiles) > 1):
						subprocess.call("cat system*img > system.img", shell =True)

						
						   

					###############################
					#If system.img, then we note
					#this so we can try to extract.
					###############################
					if((os.path.isfile("system.img") or os.path.isfile("system.img.ext4") or os.path.isfile("system.image"))):
						officialFirmwareFolder = str(firmwareFolder)
						break

					
			if(officialFirmwareFolder == ""):
				raise Exception("Firmware folder with system.img not found")
			
			if(officialFirmwareFolder == "/home/temp/updatefile"):
				print("I AM HERE")
					systemNewDatFiles = [fn for fn in glob.glob("system.new.dat.*")]
					print("----------------------")
					print(systemNewDatFiles)
					if( len(systemNewDatFiles) > 1 ):
						count = 0
						for systemNewDatFile in systemNewDatFiles:
							subprocess.call("python3 " + "\"" + toolsDir + "/sdat2img/sdat2img.py\" system.transfer.list " + systemNewDatFile, shell=True)
							new_name = "system" + str(count) + ".img"
							subprocess.call("mv system.img " + new_name)
							count = count + 1




 

			##################
			#Attempt to Mount.
			##################
			
			if(os.path.isfile("system.img")):
				mount("system.img", toolsDir)
			elif(os.path.isfile("system.image")):
				mount("system.image", toolsDir)
			elif(os.path.isfile("system.img.ext4")):
				mount("system.img.ext4", toolsDir)
			elif(os.path.isfile("system.img.lz4")):
				mount("system.img.lz4", toolsDir)
			else:
				raise Exception("No system.img, payload.bin, or Update.app was found")
			

			if(len(os.listdir("mountedImage")) == 0):
				raise Exception("Mounting Failed")

			#############################
			#Attempt to copy build.prop 
			#& identify version number.
			#############################
			topLevelDir = ""
			
			#Finding location of oat, framework, & etc files
			if(not (os.path.isdir("./mountedImage/framework") and os.path.isdir("./mountedImage/app") and os.path.isfile("./mountedImage/build.prop"))):
				if(os.path.isdir("./mountedImage/system")):
					if(not (os.path.isdir("./mountedImage/system/framework") and os.path.isdir("./mountedImage/system/app") and os.path.isfile("./mountedImage/system/build.prop"))):
						 raise Exception("Can't find framework/app folders or build.prop.")
					else:
						topLevelDir = "system/"

			subprocess.call("mkdir -p AllFiles", shell=True)
			subprocess.call("cp ./mountedImage/" + topLevelDir + "build.prop ./AllFiles/", shell=True)


			vNum = "Unassigned"
			vendor = "Unassigned"
			romName = shortZipName[:5]
			original_file = shortZipName.rsplit( ".", 1 )[ 0 ]

			if(os.path.isfile("./AllFiles/build.prop")):
				with open("./AllFiles/build.prop") as buildProp:
					line = buildProp.readline()
					while line != '': 
						if("build.version.release" in line):
							vNum = ((line.split("="))[1]).strip()
						elif("ro.build.fingerprint" in line):
							vendor = ((line.split("="))[1]).strip()
							vendor = (vendor.split("/"))[0]
							vendor = vendor.lower()
							match = re.search('^([a-zA-Z]+).*', vendor)
							vendor = match.group(1)
						elif("ro.product.system.manufacturer" in line):
							vendor = ((line.split("="))[1]).strip()
						elif("ro.product.model" in line):
							romName = ((line.split("="))[1]).strip()
						elif("ro.product.system.model" in line):
							romName = ((line.split("="))[1]).strip()

						line = buildProp.readline()


			if(not vNum[:1].isdigit()):
				vNum = "Unassigned"

			if(vNum[0] == "1"):
				# with open("time.txt" , 'a') as file:
				# 	now = datetime.now()
				# 	file.write("Starting time: " + now.strftime("%H:%M:%S"))
				
				copyFromMounted10(topLevelDir)
				makeFinalAndWorking(topLevelDir)
				decompileAllFrameworkServices10(officialFirmwareFolder, topLevelDir, toolsDir)
				decompileFrameworkAPKs10(officialFirmwareFolder, topLevelDir, toolsDir)
				
				# with open("time.txt" , 'a') as file:
				# 	now = datetime.now()
				# 	file.write("App decompile start: " + now.strftime("%H:%M:%S"))
				
				# decompileApps10(officialFirmwareFolder, topLevelDir, toolsDir)
				
				# with open("time.txt" , 'a') as file:
				# 	now = datetime.now()
				# 	file.write("App decompile stop: " + now.strftime("%H:%M:%S"))
				
				createOutputDirectory(romDir, vendor, vNum, romName, original_file ,file)
			
			elif(vNum[0] == "9"):
				copyFromMounted(topLevelDir)
				makeFinalAndWorking(topLevelDir)
				decompileFrameworkServices9(officialFirmwareFolder, toolsDir)
				decompileOtherFrameworkServices9(officialFirmwareFolder, toolsDir)
				decompileFrameworkAPKs9(officialFirmwareFolder, toolsDir)
				# decompileApps9(officialFirmwareFolder, toolsDir)
				createOutputDirectory(romDir, vendor, vNum, romName, original_file ,file)
		
			elif(vNum[0] == "8"):
				isEightPointOne = False
				if("8.1" in vNum):
					isEightPointOne = True

				copyFromMounted(topLevelDir)
				makeFinalAndWorking(topLevelDir)
				decompileFrameworkServices8(officialFirmwareFolder, isEightPointOne, toolsDir)
				decompileOtherFrameworkServices8(officialFirmwareFolder, isEightPointOne, toolsDir)
				# decompileFrameworkAPKs8(officialFirmwareFolder, toolsDir)
				decompileApps8(officialFirmwareFolder, isEightPointOne, toolsDir)
			


			##############################
			#Writing version info to file. 
			#Moving ROM to subdirectory.
			#############################
			print("\n*Decompilation Over! Writing version info to file*\n")
			versionsLog.write("\n" + shortZipName + ": " + vNum + " " + vendor + " " + romName)

		#############################
		#Write error info to file.  
		#Move ROM to error directory.
		#############################    
		except Exception as e:
			print(str(e))
			print(traceback.format_exc())

			print("\n*Failure! Logging & proceeding to next available ROM*\n")
			errorLog.write("\n" + shortZipName + " Failure")
			errorLog.write("\n***********************")
			errorLog.write("\n" + str(e))
			errorLog.write("\n" + traceback.format_exc())

			subprocess.call("mv \"" + file + "\" "  + "\"" + romDir + "/Errors\"", shell=True)           

	   
		#############################
		#Unmount & remove unzipped 
		#directory, if applicable. 
		#############################
		finally:

			print("\n ** Unmounting... **")
			subprocess.call("umount \"" + officialFirmwareFolder + "/mountedImage" + "\"", shell=True)

			print("\n ** Removing temporary directory **")
			subproess.call("rm -rf /home/temp", shell=True)
			continue


	########################################
	#Close version/error files.
	########################################
	print("\n ** Decompilation process over. Output folders in \"ROMs\" directory. **")
	errorLog.close()
	versionsLog.close()


if __name__ == "__main__":
	main()
